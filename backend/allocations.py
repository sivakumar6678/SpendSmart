"""Checkpoint 3.1: income allocation templates and per-income plans.

Flow: Income -> (optional template | manual lines) -> DRAFT plan with
computed line amounts -> explicit Approve (applies effects atomically)
or Reject. Drafts move no money. Approval effects:

- pocket:    SavingsPocket.reserved_amount += line amount
             (capacity re-checked against live account balance; the
             pocket's account must be the income's account)
- goal:      SavingGoal.current_amount += line amount (+ completion
             notification, same dedupe rule as goal updates)
- budget:    Budget.amount for that category/month/year += line amount
             (created if missing; budgets still never move money)
- spending:  remainder marker only — no account or ledger effect

Percent lines use exact Decimal arithmetic; rounding residue goes to
the largest computed line so allocations never exceed the income.
Approving locks the income: its amount/date/account/source cannot be
edited afterwards (409), since plans snapshot against them.

Income identity fields are also locked once an APPROVED allocation
exists: they are the amounts plans snapshot against, so editing them
after approval would silently invalidate applied effects. This is
enforced in routes.py update/delete paths via approved_allocation_for.
"""
from datetime import datetime, timezone
from decimal import Decimal

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy.exc import IntegrityError

from accounts import PocketCapacityError, _check_pocket_capacity, assert_pocket_capacity
from extensions import db
from models import (AllocationTemplate, AllocationTemplateRule, Budget,
                    Income, IncomeAllocation, IncomeAllocationLine,
                    SavingsPocket, SavingGoal, User)
from money import CENT, ZERO_MONEY, finite_amount, nonnegative_amount, positive_amount

allocations_bp = Blueprint('allocations', __name__)
DESTINATIONS = ('pocket', 'goal', 'budget', 'spending')


def approved_allocation_for(user_id, income_id):
    return IncomeAllocation.query.filter_by(
        user_id=user_id, income_id=income_id, status='approved').first()


def _budget_category_label(category):
    return category or 'Total'


def _parse_line(user_id, raw, income_account_id=None):
    """Validate one desired line dict; returns normalized fields."""
    if not isinstance(raw, dict):
        raise ValueError('Each allocation line must be an object')
    kind = raw.get('destinationKind')
    if kind not in DESTINATIONS:
        raise ValueError('Choose a valid allocation destination')
    mode = raw.get('mode', 'fixed')
    if mode not in ('fixed', 'percent'):
        raise ValueError('Allocation lines use a fixed amount or a percentage')
    value = finite_amount(raw.get('value'))
    if mode == 'percent':
        if value <= 0 or value > Decimal('100'):
            raise ValueError('Percentage must be above 0 and at most 100')
    elif value <= 0:
        raise ValueError('Fixed allocation amount must be positive')

    pocket = goal = None
    budget_category = None
    label = None
    if kind == 'pocket':
        pocket_id = raw.get('pocketId')
        if type(pocket_id) is not int:
            raise ValueError('Choose a savings pocket for this line')
        pocket = SavingsPocket.query.filter_by(id=pocket_id, user_id=user_id).first()
        if pocket is None:
            raise ValueError('Choose a savings pocket you own')
        if income_account_id is not None and pocket.account_id != income_account_id:
            raise ValueError('Pocket must belong to the income’s account')
        label = pocket.name
    elif kind == 'goal':
        goal_id = raw.get('goalId')
        if type(goal_id) is not int:
            raise ValueError('Choose a saving goal for this line')
        goal = SavingGoal.query.filter_by(id=goal_id, user_id=user_id).first()
        if goal is None:
            raise ValueError('Choose a saving goal you own')
        label = goal.title
    elif kind == 'budget':
        budget_category = raw.get('budgetCategory')
        if budget_category is None:
            budget_category = ''
        if not isinstance(budget_category, str) or len(budget_category) > 100:
            raise ValueError('Enter a valid budget category')
        budget_category = budget_category.strip()
        label = _budget_category_label(budget_category)
    else:  # spending
        label = 'Spending (unallocated)'
    return dict(destination_kind=kind, pocket=pocket, goal=goal,
                budget_category=budget_category, destination_label=label,
                mode=mode, value=value)


def _compute_amounts(income_amount, parsed_lines):
    """Exact Decimal amounts; percent residue to the largest line."""
    amounts = []
    for line in parsed_lines:
        if line['mode'] == 'percent':
            amounts.append((income_amount * line['value'] / Decimal('100')).quantize(CENT))
        else:
            amounts.append(line['value'])
    fixed_total = sum((a for a, line in zip(amounts, parsed_lines) if line['mode'] == 'fixed'),
                      ZERO_MONEY)
    if fixed_total > income_amount:
        raise ValueError('Fixed allocations exceed the income amount')
    total = sum(amounts, ZERO_MONEY)
    if total > income_amount:
        excess = total - income_amount
        # Shrink the largest percent line by the residue; fixed lines are exact.
        percent_indexes = [i for i, line in enumerate(parsed_lines) if line['mode'] == 'percent']
        if not percent_indexes:
            raise ValueError('Allocations exceed the income amount')
        largest = max(percent_indexes, key=lambda i: amounts[i])
        if amounts[largest] - excess <= 0:
            raise ValueError('Allocations exceed the income amount')
        amounts[largest] -= excess
    return amounts


def _plan_lines(income, parsed_lines):
    amounts = _compute_amounts(income.amount, parsed_lines)
    planned = []
    for line, amount in zip(parsed_lines, amounts):
        planned.append(dict(
            destinationKind=line['destination_kind'],
            pocketId=line['pocket'].id if line['pocket'] else None,
            goalId=line['goal'].id if line['goal'] else None,
            budgetCategory=line['budget_category'],
            destinationLabel=line['destination_label'],
            mode=line['mode'], value=line['value'], amount=amount,
        ))
    return planned


def _line_view(line):
    return dict(
        id=line.id, destinationKind=line.destination_kind, pocketId=line.pocket_id,
        goalId=line.goal_id, budgetCategory=line.budget_category,
        destinationLabel=line.destination_label, mode=line.mode,
        value=line.value, amount=line.amount,
    )


def _allocation_view(allocation):
    lines = [_line_view(line) for line in allocation.lines]
    allocated = sum((line.amount for line in allocation.lines), ZERO_MONEY)
    return dict(
        id=allocation.id, incomeId=allocation.income_id,
        templateId=allocation.template_id, templateName=allocation.template_name,
        status=allocation.status, totalAmount=allocation.total_amount,
        allocatedAmount=allocated,
        unallocatedAmount=allocation.total_amount - allocated,
        createdAt=allocation.created_at.isoformat() if allocation.created_at else None,
        approvedAt=allocation.approved_at.isoformat() if allocation.approved_at else None,
        lines=lines,
    )


def _template_view(template):
    return dict(
        id=template.id, name=template.name,
        rules=[dict(
            id=rule.id, destinationKind=rule.destination_kind, pocketId=rule.pocket_id,
            goalId=rule.goal_id, budgetCategory=rule.budget_category,
            mode=rule.mode, value=rule.value,
        ) for rule in template.rules],
    )


def _owned_income(user_id, income_id):
    if type(income_id) is not int:
        return None
    return Income.query.filter_by(id=income_id, user_id=user_id).populate_existing().first()


def _parse_desired_lines(user_id, data, income=None):
    """Accept either templateId (+optional overrides) or explicit lines."""
    lines_raw = data.get('lines')
    if lines_raw is not None:
        if not isinstance(lines_raw, list) or not lines_raw:
            raise ValueError('Add at least one allocation line')
        if len(lines_raw) > 50:
            raise ValueError('Too many allocation lines')
        return [_parse_line(user_id, raw, income.account_id if income else None)
                for raw in lines_raw]
    template_id = data.get('templateId')
    if type(template_id) is not int:
        raise ValueError('Choose a template or add allocation lines')
    template = AllocationTemplate.query.filter_by(id=template_id, user_id=user_id).first()
    if template is None:
        raise ValueError('Choose an allocation template you own')
    parsed = []
    for rule in template.rules:
        raw = dict(destinationKind=rule.destination_kind, mode=rule.mode,
                   value=str(rule.value), pocketId=rule.pocket_id, goalId=rule.goal_id,
                   budgetCategory=rule.budget_category)
        parsed.append(_parse_line(user_id, raw, income.account_id if income else None))
    return parsed


# --- Templates ---------------------------------------------------------

@allocations_bp.get('/allocation-templates')
@jwt_required()
def list_templates():
    user_id = get_jwt_identity()
    from routes import apply_pagination
    try:
        templates = apply_pagination(AllocationTemplate.query.filter_by(user_id=user_id).order_by(
            AllocationTemplate.name, AllocationTemplate.id)).all()
    except ValueError as error:
        return jsonify(error=str(error)), 400
    return jsonify(templates=[_template_view(t) for t in templates])


@allocations_bp.post('/allocation-templates', defaults={'template_id': None})
@allocations_bp.put('/allocation-templates/<int:template_id>')
@jwt_required()
def save_template(template_id):
    user_id = get_jwt_identity()
    template = None
    if template_id is not None:
        template = AllocationTemplate.query.filter_by(id=template_id, user_id=user_id).first_or_404()
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error='Expected a template object'), 400
    name = data.get('name', template.name if template else None)
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
        return jsonify(error='Enter a template name'), 400
    name = name.strip()
    try:
        User.query.filter_by(id=user_id).with_for_update().first()
        parsed = _parse_desired_lines(user_id, data)
        duplicate = AllocationTemplate.query.filter_by(user_id=user_id, name=name)
        if template is not None:
            duplicate = duplicate.filter(AllocationTemplate.id != template.id)
        if duplicate.first():
            return jsonify(error='A template with this name already exists.'), 409
        if template is None:
            template = AllocationTemplate(user_id=user_id, name=name)
            db.session.add(template)
            db.session.flush()
        else:
            template.rules = []
            db.session.flush()
            template.name = name
        for line in parsed:
            db.session.add(AllocationTemplateRule(
                template_id=template.id,
                destination_kind=line['destination_kind'],
                pocket_id=line['pocket'].id if line['pocket'] else None,
                goal_id=line['goal'].id if line['goal'] else None,
                budget_category=line['budget_category'],
                mode=line['mode'], value=line['value'],
            ))
        db.session.commit()
    except ValueError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 400
    except IntegrityError:
        db.session.rollback()
        return jsonify(error='A template with this name already exists.'), 409
    return jsonify(_template_view(template)), 200 if template_id is not None else 201


@allocations_bp.delete('/allocation-templates/<int:template_id>')
@jwt_required()
def delete_template(template_id):
    user_id = get_jwt_identity()
    template = AllocationTemplate.query.filter_by(id=template_id, user_id=user_id).first_or_404()
    db.session.delete(template)
    db.session.commit()
    return jsonify(message='Template deleted')


# --- Per-income plans --------------------------------------------------

@allocations_bp.get('/income-allocations')
@jwt_required()
def list_allocations():
    user_id = get_jwt_identity()
    query = IncomeAllocation.query.filter_by(user_id=user_id)
    income_id = request.args.get('incomeId')
    status = request.args.get('status', '')
    if income_id:
        try:
            query = query.filter_by(income_id=int(income_id))
        except ValueError:
            return jsonify(error='Invalid income id'), 400
    if status:
        if status not in ('draft', 'approved', 'rejected'):
            return jsonify(error='Invalid allocation status'), 400
        query = query.filter_by(status=status)
    # Phase 7: bounded list (matches the platform pagination bounds).
    from routes import apply_pagination
    try:
        rows = apply_pagination(query.order_by(IncomeAllocation.created_at.desc(),
                                               IncomeAllocation.id.desc())).all()
    except ValueError as error:
        return jsonify(error=str(error)), 400
    return jsonify(allocations=[_allocation_view(a) for a in rows])


@allocations_bp.post('/income-allocations/preview')
@jwt_required()
def preview_allocation():
    """Compute exact line amounts without persisting anything."""
    user_id = get_jwt_identity()
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error='Expected an allocation object'), 400
    income = _owned_income(user_id, data.get('incomeId'))
    if income is None:
        return jsonify(error='Income not found'), 404
    if approved_allocation_for(user_id, income.id):
        return jsonify(error='This income already has an approved allocation.'), 409
    try:
        parsed = _parse_desired_lines(user_id, data, income)
        planned = _plan_lines(income, parsed)
    except ValueError as error:
        return jsonify(error=str(error)), 400
    allocated = sum((line['amount'] for line in planned), ZERO_MONEY)
    return jsonify(incomeId=income.id, incomeAmount=income.amount,
                   allocatedAmount=allocated,
                   unallocatedAmount=income.amount - allocated, lines=planned)


@allocations_bp.post('/income-allocations')
@jwt_required()
def create_allocation():
    user_id = get_jwt_identity()
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error='Expected an allocation object'), 400
    income = _owned_income(user_id, data.get('incomeId'))
    if income is None:
        return jsonify(error='Income not found'), 404
    try:
        User.query.filter_by(id=user_id).with_for_update().first()
        # AUDIT-R1: re-read the income under the lock (standard order).
        income = _owned_income(user_id, income.id)
        if income is None:
            db.session.rollback()
            return jsonify(error='Income not found'), 404
        if approved_allocation_for(user_id, income.id):
            db.session.rollback()
            return jsonify(error='This income already has an approved allocation.'), 409
        parsed = _parse_desired_lines(user_id, data, income)
        planned = _plan_lines(income, parsed)
        template = None
        if data.get('lines') is None and type(data.get('templateId')) is int:
            template = AllocationTemplate.query.filter_by(
                id=data['templateId'], user_id=user_id).first()
        allocation = IncomeAllocation(
            user_id=user_id, income_id=income.id,
            template_id=template.id if template else None,
            template_name=template.name if template else None,
            status='draft', total_amount=income.amount,
        )
        db.session.add(allocation)
        db.session.flush()
        for line in planned:
            db.session.add(IncomeAllocationLine(
                allocation_id=allocation.id,
                destination_kind=line['destinationKind'], pocket_id=line['pocketId'],
                goal_id=line['goalId'], budget_category=line['budgetCategory'],
                destination_label=line['destinationLabel'], mode=line['mode'],
                value=line['value'], amount=line['amount'],
            ))
        db.session.commit()
    except ValueError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 400
    return jsonify(_allocation_view(allocation)), 201


@allocations_bp.put('/income-allocations/<int:allocation_id>')
@jwt_required()
def update_allocation(allocation_id):
    user_id = get_jwt_identity()
    allocation = IncomeAllocation.query.filter_by(id=allocation_id, user_id=user_id).first()
    if allocation is None:
        return jsonify(error='Allocation not found'), 404
    if allocation.status != 'draft':
        return jsonify(error='Only draft allocations can be edited.'), 409
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error='Expected an allocation object'), 400
    income = _owned_income(user_id, allocation.income_id)
    if income is None:
        return jsonify(error='Income not found'), 404
    try:
        User.query.filter_by(id=user_id).with_for_update().first()
        # AUDIT-R1: re-read the allocation under the lock and re-check
        # draft status — a racing approve/reject/delete must not be
        # overwritten by a stale edit.
        allocation = IncomeAllocation.query.filter_by(
            id=allocation_id, user_id=user_id).populate_existing().with_for_update().first()
        if allocation is None:
            db.session.rollback()
            return jsonify(error='Allocation not found'), 404
        if allocation.status != 'draft':
            db.session.rollback()
            return jsonify(error='Only draft allocations can be edited.'), 409
        income = _owned_income(user_id, allocation.income_id)
        if income is None:
            db.session.rollback()
            return jsonify(error='Income not found'), 404
        parsed = _parse_desired_lines(user_id, data, income)
        planned = _plan_lines(income, parsed)
        allocation.lines = []
        db.session.flush()
        template = None
        if data.get('lines') is None and type(data.get('templateId')) is int:
            template = AllocationTemplate.query.filter_by(
                id=data['templateId'], user_id=user_id).first()
        allocation.template_id = template.id if template else None
        allocation.template_name = template.name if template else None
        allocation.total_amount = income.amount
        for line in planned:
            db.session.add(IncomeAllocationLine(
                allocation_id=allocation.id,
                destination_kind=line['destinationKind'], pocket_id=line['pocketId'],
                goal_id=line['goalId'], budget_category=line['budgetCategory'],
                destination_label=line['destinationLabel'], mode=line['mode'],
                value=line['value'], amount=line['amount'],
            ))
        db.session.commit()
    except ValueError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 400
    return jsonify(_allocation_view(allocation)), 200


@allocations_bp.post('/income-allocations/<int:allocation_id>/approve')
@jwt_required()
def approve_allocation(allocation_id):
    from routes import create_notification
    user_id = get_jwt_identity()
    allocation = IncomeAllocation.query.filter_by(id=allocation_id, user_id=user_id).first()
    if allocation is None:
        return jsonify(error='Allocation not found'), 404
    if allocation.status != 'draft':
        return jsonify(error='Only draft allocations can be approved.'), 409
    income = _owned_income(user_id, allocation.income_id)
    if income is None:
        return jsonify(error='Income not found'), 404
    try:
        User.query.filter_by(id=user_id).with_for_update().first()
        # AUDIT-R1: re-read under the lock; re-check draft status and
        # one-approved-per-income (defense in depth against a racing
        # approve of a sibling draft).
        allocation = IncomeAllocation.query.filter_by(
            id=allocation_id, user_id=user_id).populate_existing().with_for_update().first()
        if allocation is None:
            db.session.rollback()
            return jsonify(error='Allocation not found'), 404
        if allocation.status != 'draft':
            db.session.rollback()
            return jsonify(error='Only draft allocations can be approved.'), 409
        income = _owned_income(user_id, allocation.income_id)
        if income is None:
            db.session.rollback()
            return jsonify(error='Income not found'), 404
        if approved_allocation_for(user_id, income.id):
            db.session.rollback()
            return jsonify(error='This income already has an approved allocation.'), 409
        # Recompute against the live income amount (it may have changed
        # while the plan was a draft).
        parsed = []
        for line in allocation.lines:
            parsed.append(_parse_line(user_id, dict(
                destinationKind=line.destination_kind, mode=line.mode,
                value=str(line.value), pocketId=line.pocket_id, goalId=line.goal_id,
                budgetCategory=line.budget_category), income.account_id))
        planned = _plan_lines(income, parsed)
        # Aggregate pocket capacity per account BEFORE applying anything:
        # existing reserved + this batch's pocket lines must fit the live
        # balance. (Per-line checks would miss sibling lines in the batch.)
        from collections import defaultdict
        batch_by_account = defaultdict(lambda: ZERO_MONEY)
        for plan in planned:
            if plan['destinationKind'] == 'pocket':
                pocket = SavingsPocket.query.filter_by(
                    id=plan['pocketId'], user_id=user_id).first()
                batch_by_account[pocket.account_id] += plan['amount']
            elif plan['destinationKind'] == 'goal':
                # Checkpoint 3.3: goal contributions to a pocket-linked goal
                # will raise that pocket's reservation — include them in
                # the same aggregate capacity proof BEFORE applying.
                # Phase 3 remainder: account-linked goals (no pocket) are
                # capacity-checked against their account the same way —
                # existing reservations + this batch must fit the balance
                # (contributions do not raise reservations for these).
                linked_goal = SavingGoal.query.filter_by(
                    id=plan['goalId'], user_id=user_id).first()
                if linked_goal is not None and linked_goal.pocket_id:
                    linked = SavingsPocket.query.filter_by(
                        id=linked_goal.pocket_id, user_id=user_id).first()
                    if linked is not None:
                        batch_by_account[linked.account_id] += plan['amount']
                elif linked_goal is not None and linked_goal.account_id:
                    batch_by_account[linked_goal.account_id] += plan['amount']
        for account_id, batch_total in batch_by_account.items():
            _check_pocket_capacity(user_id, account_id, batch_total,
                                   exclude_pocket_id=None)
        month, year = income.date.month, income.date.year
        for line, plan in zip(allocation.lines, planned):
            line.amount = plan['amount']
            line.destination_label = plan['destinationLabel']
            kind = plan['destinationKind']
            if kind == 'pocket':
                pocket = SavingsPocket.query.filter_by(
                    id=plan['pocketId'], user_id=user_id).first()
                current_reserved = pocket.reserved_amount
                pocket.reserved_amount = current_reserved + plan['amount']
                if pocket.reserved_amount < current_reserved:
                    raise ValueError('Pocket reservation overflow')
            elif kind == 'goal':
                goal = SavingGoal.query.filter_by(id=plan['goalId'], user_id=user_id).first()
                was_completed = goal.completed
                goal.current_amount = nonnegative_amount(str(goal.current_amount + plan['amount']))
                goal.completed = goal.current_amount >= goal.target_amount
                # Checkpoint 3.3: a goal linked to a pocket also raises that
                # pocket's reservation by the contribution (its amount was
                # included in the aggregate capacity proof above).
                if goal.pocket_id:
                    linked = SavingsPocket.query.filter_by(
                        id=goal.pocket_id, user_id=user_id).first()
                    if linked is not None:
                        linked.reserved_amount = linked.reserved_amount + plan['amount']
                if goal.completed and not was_completed:
                    create_notification(
                        user_id, f"You reached your saving goal: {goal.title}!",
                        'goal_completed', dedupe_key=f'goal_completed:{goal.id}')
            elif kind == 'budget':
                budget = Budget.query.filter(
                    Budget.user_id == user_id, Budget.month == month, Budget.year == year,
                    db.func.lower(db.func.trim(db.func.coalesce(Budget.category, '')))
                    == (plan['budgetCategory'] or '').lower()).first()
                if budget is None:
                    budget = Budget(user_id=user_id, category=plan['budgetCategory'] or '',
                                    amount=plan['amount'], month=month, year=year)
                    db.session.add(budget)
                    db.session.flush()
                else:
                    budget.amount = nonnegative_amount(str(budget.amount + plan['amount']))
            # spending: remainder marker, no ledger effect by design.
        allocation.total_amount = income.amount
        allocation.status = 'approved'
        allocation.approved_at = datetime.now(timezone.utc)
        db.session.flush()
        # AUDIT-R1: capacity must still hold after every pocket/goal
        # effect in this transaction (aggregate batch proof already
        # ran pre-apply; this is the final flush-verified check).
        for account_id in batch_by_account:
            assert_pocket_capacity(user_id, account_id, income.date)
        db.session.commit()
    except PocketCapacityError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 409
    except ValueError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 400
    except IntegrityError:
        db.session.rollback()
        return jsonify(error='Allocation conflicts with existing records.'), 409
    return jsonify(_allocation_view(allocation)), 200


@allocations_bp.post('/income-allocations/<int:allocation_id>/reject')
@jwt_required()
def reject_allocation(allocation_id):
    user_id = get_jwt_identity()
    allocation = IncomeAllocation.query.filter_by(id=allocation_id, user_id=user_id).first()
    if allocation is None:
        return jsonify(error='Allocation not found'), 404
    if allocation.status != 'draft':
        return jsonify(error='Only draft allocations can be rejected.'), 409
    # AUDIT-R1: standard lock order + status re-check under lock.
    User.query.filter_by(id=user_id).with_for_update().first()
    allocation = IncomeAllocation.query.filter_by(
        id=allocation_id, user_id=user_id).populate_existing().with_for_update().first()
    if allocation is None or allocation.status != 'draft':
        db.session.rollback()
        return jsonify(error='Only draft allocations can be rejected.'), 409
    allocation.status = 'rejected'
    db.session.commit()
    return jsonify(_allocation_view(allocation)), 200


@allocations_bp.delete('/income-allocations/<int:allocation_id>')
@jwt_required()
def delete_allocation(allocation_id):
    user_id = get_jwt_identity()
    allocation = IncomeAllocation.query.filter_by(id=allocation_id, user_id=user_id).first()
    if allocation is None:
        return jsonify(error='Allocation not found'), 404
    if allocation.status == 'approved':
        return jsonify(error='Approved allocations are permanent records and cannot be deleted.'), 409
    # AUDIT-R1: standard lock order + re-check under lock so a racing
    # approve cannot be deleted out from under its applied effects.
    User.query.filter_by(id=user_id).with_for_update().first()
    allocation = IncomeAllocation.query.filter_by(
        id=allocation_id, user_id=user_id).populate_existing().with_for_update().first()
    if allocation is None or allocation.status == 'approved':
        db.session.rollback()
        return jsonify(error='Approved allocations are permanent records and cannot be deleted.'), 409
    db.session.delete(allocation)
    db.session.commit()
    return jsonify(message='Allocation deleted')
