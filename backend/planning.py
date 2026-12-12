"""Checkpoint 3.5: planned expenses + financial calendar.

Planned expenses are forecasts, kept strictly separate from actual
transactions (module 02 planning rules). Confirm converts one plan to
exactly one real audited expense; cancel creates nothing.

The calendar aggregates commitments that already exist elsewhere —
schedule next-due occurrences (expanded read-only over the month),
loan EMI due dates, credit-card due days, saving-goal deadlines, and
planned expenses — without creating, advancing, or mutating anything.
Actual transactions remain separate from forecasts.
"""
from calendar import monthrange
from datetime import date

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from accounts import owned_account_id
from entry_changes import record_change, snapshot
from extensions import db
from models import (Account, CreditCard, Income, Loan, PlannedExpense,
                    SavingGoal, Schedule, Transaction, User)
from money import ZERO_MONEY, positive_amount
from schedules import AUTOMATIC_CATCHUP_LIMIT, next_date

planning_bp = Blueprint('planning', __name__)


def _planned_view(plan):
    return dict(
        id=plan.id, title=plan.title, category=plan.category, amount=plan.amount,
        plannedDate=plan.planned_date.isoformat(), accountId=plan.account_id,
        notes=plan.notes, status=plan.status, transactionId=plan.transaction_id,
    )


@planning_bp.get('/planned-expenses')
@jwt_required()
def list_planned():
    user_id = get_jwt_identity()
    status = request.args.get('status', '')
    if status and status not in ('planned', 'confirmed', 'cancelled'):
        return jsonify(error='Invalid planned-expense status'), 400
    query = PlannedExpense.query.filter_by(user_id=user_id)
    if status:
        query = query.filter_by(status=status)
    rows = query.order_by(PlannedExpense.planned_date.asc(), PlannedExpense.id.asc()).all()
    return jsonify(planned=[_planned_view(p) for p in rows])


@planning_bp.post('/planned-expenses', defaults={'plan_id': None})
@planning_bp.put('/planned-expenses/<int:plan_id>')
@jwt_required()
def save_planned(plan_id):
    user_id = get_jwt_identity()
    plan = None
    if plan_id is not None:
        plan = PlannedExpense.query.filter_by(id=plan_id, user_id=user_id).first_or_404()
        if plan.status != 'planned':
            return jsonify(error='Only planned expenses still awaiting confirmation can be edited.'), 409
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error='Expected a planned-expense object'), 400
    title = data.get('title', plan.title if plan else None)
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 120:
        return jsonify(error='Enter a title for this planned expense'), 400
    category = data.get('category', plan.category if plan else None)
    if not isinstance(category, str) or not 1 <= len(category.strip()) <= 100:
        return jsonify(error='Enter a category for this planned expense'), 400
    try:
        amount = positive_amount(data.get('amount', plan.amount if plan else None))
        date_raw = data.get('plannedDate', plan.planned_date.isoformat() if plan else None)
        planned_date = date.fromisoformat(date_raw)
        if planned_date.year > 9997:
            raise ValueError('Choose a date before year 9998')
        account_id = owned_account_id(user_id, data.get('accountId', plan.account_id if plan else None))
        notes = data.get('notes', plan.notes if plan else '')
        if not isinstance(notes, str) or len(notes) > 255:
            raise ValueError('Notes must be at most 255 characters')
    except (TypeError, ValueError) as error:
        return jsonify(error=str(error)), 400
    if plan is None:
        plan = PlannedExpense(user_id=user_id)
    plan.title, plan.category = title.strip(), category.strip()
    plan.amount, plan.planned_date = amount, planned_date
    plan.account_id, plan.notes = account_id, notes
    db.session.add(plan)
    db.session.commit()
    return jsonify(_planned_view(plan)), 200 if plan_id is not None else 201


@planning_bp.post('/planned-expenses/<int:plan_id>/confirm')
@jwt_required()
def confirm_planned(plan_id):
    """Convert a planned expense to one real audited expense (one-shot)."""
    user_id = get_jwt_identity()
    plan = PlannedExpense.query.filter_by(id=plan_id, user_id=user_id).first()
    if plan is None:
        return jsonify(error='Planned expense not found'), 404
    if plan.status != 'planned':
        return jsonify(error='This planned expense has already been processed.'), 409
    User.query.filter_by(id=user_id).with_for_update().first()
    plan = PlannedExpense.query.filter_by(id=plan_id, user_id=user_id).with_for_update().first()
    if plan is None or plan.status != 'planned':
        db.session.rollback()
        return jsonify(error='This planned expense has already been processed.'), 409
    expense = Transaction(
        user_id=user_id, account_id=plan.account_id, category=plan.category,
        amount=plan.amount, date=plan.planned_date,
        payment_method='Cash', notes=plan.notes or plan.title,
    )
    db.session.add(expense)
    db.session.flush()
    record_change(user_id, 'expense', expense.id, 'create', None,
                  snapshot(expense, 'expense'))
    plan.status = 'confirmed'
    plan.transaction_id = expense.id
    db.session.commit()
    return jsonify(_planned_view(plan)), 200


@planning_bp.post('/planned-expenses/<int:plan_id>/cancel')
@jwt_required()
def cancel_planned(plan_id):
    user_id = get_jwt_identity()
    plan = PlannedExpense.query.filter_by(id=plan_id, user_id=user_id).first()
    if plan is None:
        return jsonify(error='Planned expense not found'), 404
    if plan.status != 'planned':
        return jsonify(error='This planned expense has already been processed.'), 409
    plan.status = 'cancelled'
    db.session.commit()
    return jsonify(_planned_view(plan)), 200


@planning_bp.delete('/planned-expenses/<int:plan_id>')
@jwt_required()
def delete_planned(plan_id):
    user_id = get_jwt_identity()
    plan = PlannedExpense.query.filter_by(id=plan_id, user_id=user_id).first_or_404()
    if plan.status == 'confirmed':
        return jsonify(error='Confirmed planned expenses are records and cannot be deleted.'), 409
    db.session.delete(plan)
    db.session.commit()
    return jsonify(message='Planned expense deleted')


def _valid_month_year():
    today = date.today()
    try:
        month = int(request.args.get('month', today.month))
        year = int(request.args.get('year', today.year))
        if not 1 <= month <= 12 or not 1900 <= year <= 9998:
            raise ValueError
    except (TypeError, ValueError):
        return None, None
    return month, year


@planning_bp.get('/calendar')
@jwt_required()
def financial_calendar():
    """Month view of commitments. Read-only: creates/advances nothing."""
    user_id = get_jwt_identity()
    month, year = _valid_month_year()
    if month is None:
        return jsonify(error='Choose a valid month and year'), 400
    start = date(year, month, 1)
    end = date(year + (month == 12), month % 12 + 1, 1)
    events = []

    def add(event_date, kind, title, amount, ref_id=None):
        if start <= event_date < end:
            events.append(dict(date=event_date.isoformat(), kind=kind, title=title,
                               amount=amount, refId=ref_id))

    # Recurring schedules: expand occurrences read-only over this month
    # (advance a cursor; never mutate next_due or create entries here).
    for item in Schedule.query.filter_by(user_id=user_id, active=True).all():
        cursor = item.next_due
        guard = 0
        while cursor < end and guard < AUTOMATIC_CATCHUP_LIMIT * 4:
            add(cursor, item.kind, item.title, item.amount, item.id)
            try:
                cursor = next_date(cursor, item.frequency, item.anchor_date)
            except (OverflowError, ValueError):
                break
            guard += 1

    # Loans: next EMI/due date within the month.
    for loan in Loan.query.filter_by(user_id=user_id).all():
        if loan.next_due:
            add(loan.next_due, 'loan', loan.name, loan.expected_emi, loan.id)

    # Credit cards: due day each month.
    last_day = monthrange(year, month)[1]
    for card in CreditCard.query.filter_by(user_id=user_id).all():
        add(date(year, month, min(card.due_day, last_day)), 'card_due',
            f'{card.name} due', None, card.id)

    # Saving goals: deadlines.
    for goal in SavingGoal.query.filter_by(user_id=user_id).all():
        add(goal.target_date, 'goal', goal.title,
            goal.target_amount - goal.current_amount, goal.id)

    # Planned expenses still awaiting confirmation.
    for plan in PlannedExpense.query.filter_by(user_id=user_id, status='planned').all():
        add(plan.planned_date, 'planned', plan.title, plan.amount, plan.id)

    # Account names for savings-contribution context are unnecessary here;
    # accounts themselves are fetched by the Accounts page.

    events.sort(key=lambda e: (e['date'], e['kind'], e['title']))
    by_day = {}
    for event in events:
        by_day.setdefault(event['date'], []).append(event)
    month_total = sum((e['amount'] for e in events if e['amount'] is not None), ZERO_MONEY)
    return jsonify(month=month, year=year, events=events, byDay=by_day,
                   monthTotal=month_total), 200
