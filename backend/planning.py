"""Checkpoint 3.5: planned expenses + financial calendar.

Planned expenses are forecasts, kept strictly separate from actual
transactions (module 02 planning rules). Confirm converts one plan to
one audited expense or linked card payment. Cancelling creates nothing.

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

from accounts import _loan_totals, PocketCapacityError, assert_pocket_capacity, owned_account_id
from entry_changes import record_change, snapshot
from extensions import db
from models import (CreditCard, Loan, PlannedExpense,
                    SavingGoal, Schedule, Transaction, User)
from money import ZERO_MONEY, positive_amount
from schedules import due_dates

planning_bp = Blueprint('planning', __name__)


LEGACY_BILL_NOTE = 'Card / Pay Later settlement planned from Accounts'


def _legacy_bill(plan):
    return plan.card_id is None and plan.notes == LEGACY_BILL_NOTE and plan.status == 'planned'


def _planned_view(plan):
    return dict(
        id=plan.id, title=plan.title, category=plan.category, amount=plan.amount,
        plannedDate=plan.planned_date.isoformat(), accountId=plan.account_id,
        notes=plan.notes, status=plan.status, transactionId=plan.transaction_id,
        cardId=plan.card_id, cardPaymentId=plan.card_payment_id, needsCard=_legacy_bill(plan),
    )


def _payment_limit(plan, bill):
    # Do not apply a past statement's instruction to a new cycle.
    if plan.bill_date:
        if plan.bill_date.isoformat() != bill['billedDate']:
            return ZERO_MONEY
        return bill['totalDue']
    return max(ZERO_MONEY, bill['outstanding'])


def planned_rows(user_id, today, status=''):
    """Use one projection for the planner, calendar and available-to-spend calculation."""
    from accounts import _card_view
    query = PlannedExpense.query.filter_by(user_id=user_id)
    if status:
        query = query.filter_by(status=status)
    plans = query.order_by(PlannedExpense.planned_date, PlannedExpense.id).all()
    if status and status != 'planned':
        return [_planned_view(plan) for plan in plans]
    bills = {card.id: _card_view(user_id, card, today)
             for card in CreditCard.query.filter_by(user_id=user_id).all()}
    remaining = {key: bill['totalDue'] for key, bill in bills.items()}
    rows = []
    for plan in plans:
        row = _planned_view(plan)
        if plan.card_id in bills:
            row['cardName'] = bills[plan.card_id]['name']
        if plan.status == 'planned' and plan.card_id:
            bill = bills.get(plan.card_id)
            if not bill or plan.amount > _payment_limit(plan, bill):
                row['needsReview'] = True
            else:
                if bill['totalDue']:
                    row['dueDate'] = bill['dueDate']
                remaining[plan.card_id] = max(ZERO_MONEY, remaining[plan.card_id] - plan.amount)
        elif _legacy_bill(plan):
            # Legacy reminders may suppress a duplicate display only. They can
            # never authorize a payment until the owner explicitly links a card.
            matches = [key for key, bill in bills.items()
                       if plan.title == bill['name'] + ' bill' and row['plannedDate'] == bill['dueDate']]
            if len(matches) == 1 and plan.amount <= remaining[matches[0]]:
                remaining[matches[0]] -= plan.amount
            else:
                row['needsReview'] = True
        rows.append(row)
    for key, amount in remaining.items():
        if amount > ZERO_MONEY:
            bill = bills[key]
            rows.append(dict(
                id=f'card-{key}', title=bill['name'] + ' bill', category='Bills',
                amount=amount, plannedDate=bill['dueDate'], accountId=None,
                notes='Remaining statement balance', status='planned', transactionId=None,
                isCardBill=True, cardId=key, payLater=bill['payLater']))
    return sorted(rows, key=lambda row: (row['plannedDate'], str(row['id'])))


@planning_bp.get('/planned-expenses')
@jwt_required()
def list_planned():
    status = request.args.get('status', '')
    if status and status not in ('planned', 'confirmed', 'cancelled'):
        return jsonify(error='Invalid planned-expense status'), 400
    return jsonify(planned=planned_rows(get_jwt_identity(), date.today(), status))


def _locked_plan(user_id, plan_id):
    # Use the same lock order for editing, confirming, cancelling and
    # deleting. Read status only after acquiring both locks.
    User.query.filter_by(id=user_id).with_for_update().first()
    return PlannedExpense.query.filter_by(
        id=plan_id, user_id=user_id).with_for_update().first_or_404()


@planning_bp.post('/planned-expenses', defaults={'plan_id': None})
@planning_bp.put('/planned-expenses/<int:plan_id>')
@jwt_required()
def save_planned(plan_id):
    user_id = get_jwt_identity()
    if plan_id is None:
        User.query.filter_by(id=user_id).with_for_update().first()
        plan = None
    else:
        plan = _locked_plan(user_id, plan_id)
        if plan.status != 'planned':
            db.session.rollback()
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
        card_id = data.get('cardId', plan.card_id if plan else None)
        if plan and plan.card_id and card_id != plan.card_id:
            raise ValueError('Cannot change the card on a payment plan')
        if plan and _legacy_bill(plan) and not card_id:
            raise ValueError('Select the card before saving this payment plan')
        bill_date = None
        if card_id is not None:
            from accounts import _card_view, _owned_card
            card = _owned_card(user_id, card_id)
            if card is None or account_id is None:
                raise ValueError('Choose a valid card and payment account')
            existing = PlannedExpense.query.filter_by(user_id=user_id, card_id=card_id, status='planned')
            if plan:
                existing = existing.filter(PlannedExpense.id != plan.id)
            if existing.first():
                return jsonify(error='This card already has a payment plan. Edit the existing one.'), 409
            bill = _card_view(user_id, card)
            if amount > (bill['totalDue'] or bill['outstanding']):
                raise ValueError('Payment exceeds the remaining bill or balance')
            if bill['totalDue']:
                bill_date = date.fromisoformat(bill['billedDate'])
            category = 'Bills'
        notes = data.get('notes', plan.notes if plan else '')
        if not isinstance(notes, str) or len(notes) > 255:
            raise ValueError('Notes must be at most 255 characters')
    except (TypeError, ValueError) as error:
        db.session.rollback()
        return jsonify(error=str(error)), 400
    if plan is None:
        plan = PlannedExpense(user_id=user_id)
    plan.title, plan.category = title.strip(), category.strip()
    plan.amount, plan.planned_date = amount, planned_date
    plan.account_id, plan.notes = account_id, notes
    plan.card_id, plan.bill_date = card_id, bill_date
    db.session.add(plan)
    db.session.commit()
    return jsonify(_planned_view(plan)), 200 if plan_id is not None else 201


@planning_bp.post('/planned-expenses/<int:plan_id>/confirm')
@jwt_required()
def confirm_planned(plan_id):
    """Record one audited purchase or card settlement under the owner lock."""
    user_id = get_jwt_identity()
    plan = _locked_plan(user_id, plan_id)
    if plan.status != 'planned':
        db.session.rollback()
        return jsonify(error='This planned expense has already been processed.'), 409
    if _legacy_bill(plan):
        return jsonify(error='Edit this reminder and select its card before paying.'), 409
    if plan.card_id:
        from accounts import _card_view, _owned_card, record_card_payment
        card = _owned_card(user_id, plan.card_id)
        if card is None or plan.amount > _payment_limit(plan, _card_view(user_id, card)):
            return jsonify(error='This bill changed. Review the plan before paying.'), 409
        if plan.planned_date > date.today():
            return jsonify(error='Change the payment date to today or earlier before recording payment.'), 409
        try:
            payment = record_card_payment(user_id, card, plan.account_id, plan.amount, plan.planned_date)
            plan.card_payment_id = payment.id
            plan.status = 'confirmed'
            db.session.commit()
            return jsonify(_planned_view(plan)), 200
        except ValueError as error:
            db.session.rollback()
            return jsonify(error=str(error)), 409
    expense = Transaction(
        user_id=user_id, account_id=plan.account_id, category=plan.category,
        amount=plan.amount, date=plan.planned_date,
        payment_method='Cash', notes=plan.notes or plan.title,
    )
    db.session.add(expense)
    db.session.flush()
    record_change(user_id, 'expense', expense.id, 'create', None,
                  snapshot(expense, 'expense'))
    # AUDIT-R1: confirming materializes a real expense — pockets must
    # still fit. The plan stays 'planned' on rejection (rollback).
    try:
        assert_pocket_capacity(user_id, plan.account_id, plan.planned_date)
    except PocketCapacityError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 409
    plan.status = 'confirmed'
    plan.transaction_id = expense.id
    db.session.commit()
    return jsonify(_planned_view(plan)), 200


@planning_bp.post('/planned-expenses/<int:plan_id>/cancel')
@jwt_required()
def cancel_planned(plan_id):
    user_id = get_jwt_identity()
    plan = _locked_plan(user_id, plan_id)
    if plan.status != 'planned':
        db.session.rollback()
        return jsonify(error='This planned expense has already been processed.'), 409
    plan.status = 'cancelled'
    db.session.commit()
    return jsonify(_planned_view(plan)), 200


@planning_bp.delete('/planned-expenses/<int:plan_id>')
@jwt_required()
def delete_planned(plan_id):
    user_id = get_jwt_identity()
    plan = _locked_plan(user_id, plan_id)
    if plan.status == 'confirmed':
        db.session.rollback()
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
    """Month view of commitments. Read-only: creates/advances nothing.

    Phase 3 remainder (user decision 2026-12-12): identity dedup —
    expanded schedule occurrences are suppressed on due dates whose
    occurrence already materialized an entry (AUDIT-R2 linkage);
    totals split into expectedIn/expectedOut (goal deadlines listed
    but excluded from both — targets, not commitments); expansion is
    flagged truncated instead of silently omitting events."""
    user_id = get_jwt_identity()
    month, year = _valid_month_year()
    if month is None:
        return jsonify(error='Choose a valid month and year'), 400
    start = date(year, month, 1)
    end = date(year + (month == 12), month % 12 + 1, 1)
    events = []
    truncated = False
    expected_in = ZERO_MONEY
    expected_out = ZERO_MONEY

    def add(event_date, kind, title, amount, ref_id=None, direction=None):
        nonlocal expected_in, expected_out
        if start <= event_date < end:
            events.append(dict(date=event_date.isoformat(), kind=kind, title=title,
                               amount=amount, refId=ref_id, direction=direction))
            if amount is not None:
                if direction == 'in':
                    expected_in += amount
                elif direction == 'out':
                    expected_out += amount

    # Materialized occurrence due-dates per schedule (dedup identity).
    from models import ScheduleOccurrence
    materialized = {}
    for occ in (ScheduleOccurrence.query
                .join(Schedule, Schedule.id == ScheduleOccurrence.schedule_id)
                .filter(Schedule.user_id == user_id,
                        ScheduleOccurrence.entry_id.isnot(None),
                        ScheduleOccurrence.due_date >= start,
                        ScheduleOccurrence.due_date < end).all()):
        materialized.setdefault(occ.schedule_id, set()).add(occ.due_date)

    # Recurring schedules: expand occurrences read-only over this month
    # (advance a cursor; never mutate next_due or create entries here).
    for item in Schedule.query.filter_by(user_id=user_id, active=True).all():
        done = materialized.get(item.id, set())
        for cursor in due_dates(item, start, date(year, month, monthrange(year, month)[1])):
            if cursor not in done:
                add(cursor, item.kind, item.title, item.amount, item.id,
                    'in' if item.kind == 'income' else 'out')

    # Loans: next EMI/due date within the month (borrowed = outflow,
    # lent = inflow; principal repayment vs receipt stays out of totals
    # beyond the expected EMI amount shown).
    for loan in Loan.query.filter_by(user_id=user_id).all():
        if (loan.next_due and start <= loan.next_due < end
                and _loan_totals(user_id, loan)[0] < loan.principal_amount):
            add(loan.next_due, 'loan', loan.name, loan.expected_emi, loan.id,
                'out' if loan.direction == 'borrowed' else 'in')

    # Show unpaid, already issued statements once. A scheduled portion is
    # counted on its planned date and only the remainder on the due date.
    for row in planned_rows(user_id, date.today(), 'planned'):
        if row.get('needsReview'):
            continue
        derived = row.get('isCardBill')
        add(date.fromisoformat(row['plannedDate']), 'card_due' if derived else 'planned',
            row['title'], row['amount'], row['cardId'] if derived else row['id'], 'out')

    # Saving goals: deadlines (listed, excluded from totals).
    for goal in SavingGoal.query.filter_by(user_id=user_id, completed=False).all():
        add(goal.target_date, 'goal', goal.title,
            goal.target_amount - goal.current_amount, goal.id)

    events.sort(key=lambda e: (e['date'], e['kind'], e['title'], e['refId']))
    by_day = {}
    for event in events:
        by_day.setdefault(event['date'], []).append(event)
    return jsonify(month=month, year=year, events=events, byDay=by_day,
                   expectedIn=expected_in, expectedOut=expected_out,
                   truncated=truncated), 200
