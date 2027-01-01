from calendar import monthrange
from datetime import date, timedelta

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy.exc import IntegrityError

from accounts import PocketCapacityError, assert_pocket_capacity, owned_account_id
from extensions import db
from models import Schedule, ScheduleOccurrence, Income, Transaction
from money import positive_amount

schedules_bp = Blueprint('schedules', __name__)


def next_date(due, frequency, anchor):
    if frequency == 'weekly':
        return due + timedelta(days=7)
    if frequency == 'monthly':
        year, month = due.year + (due.month == 12), due.month % 12 + 1
    else:
        year, month = due.year + 1, anchor.month
    return date(year, month, min(anchor.day, monthrange(year, month)[1]))


def due_dates(item, start, end):
    """Expand the inclusive display window without running the posting catch-up loop."""
    cursor = item.next_due
    if cursor < start:
        if item.frequency == 'weekly':
            cursor = start + timedelta(days=(cursor - start).days % 7)
        else:
            month = start.month if item.frequency == 'monthly' else item.anchor_date.month
            cursor = date(start.year, month, min(item.anchor_date.day, monthrange(start.year, month)[1]))
            if cursor < start:
                cursor = next_date(cursor, item.frequency, item.anchor_date)
    while cursor <= end:
        yield cursor
        try:
            cursor = next_date(cursor, item.frequency, item.anchor_date)
        except (OverflowError, ValueError):
            break


MODES = ('confirm', 'reminder', 'automatic')
# Automatic catch-up cap per schedule per load, so a long pause cannot
# flood entries in one request; remaining due dates process next load.
AUTOMATIC_CATCHUP_LIMIT = 12


def serialize(item):
    return dict(id=item.id, title=item.title, kind=item.kind, amount=item.amount,
                label=item.label, paymentMethod=item.payment_method, accountId=item.account_id,
                frequency=item.frequency, nextDue=item.next_due.isoformat(), active=item.active,
                mode=item.mode, isSubscription=item.is_subscription)


def _materialize(item, due, action):
    """Shared occurrence path (Checkpoint 3.4): compare-and-set advance,
    occurrence row, optional entry + audit — identical for manual and
    automatic recording so behaviour cannot diverge. Caller holds the
    schedule row lock and commits. Returns True if processed now.

    AUDIT-R1: an expense occurrence that would breach pocket capacity
    raises PocketCapacityError BEFORE the CAS advance/flush would have
    committed, so the caller can leave next_due untouched (the
    occurrence stays pending and is not silently dropped). Expense
    schedules also serialize on the user row (standard lock order)."""
    # AUDIT-R1: serialize expense recording on the user row (standard
    # lock order), then prove capacity against the projected balance
    # at the due date before advancing anything.
    if action == 'record' and item.kind == 'expense':
        from models import User as _User
        _User.query.filter_by(id=item.user_id).with_for_update().first()
    existing = ScheduleOccurrence.query.filter_by(schedule_id=item.id, due_date=due).first()
    if existing:
        return False
    if action == 'record' and item.kind == 'expense' and item.account_id is not None:
        # AUDIT-R1 fix (user gate): unassigned (account-less) entries
        # cannot breach any pocket; only account-funded ones are proved.
        from accounts import _account_balances, _reserved_for
        from money import ZERO_MONEY as _ZERO
        balances = _account_balances(item.user_id, due)
        reserved = _reserved_for(item.user_id, item.account_id)
        projected = balances.get(item.account_id, _ZERO) - item.amount
        if reserved > projected:
            raise PocketCapacityError(
                'This would spend money reserved in savings pockets. '
                'Reduce the pocket reservation first.')
    following = next_date(due, item.frequency, item.anchor_date)
    changed = Schedule.query.filter_by(id=item.id, next_due=due, active=True).update(
        {Schedule.next_due: following}, synchronize_session=False)
    if changed != 1:
        return False
    occurrence = ScheduleOccurrence(schedule_id=item.id, due_date=due, action=action)
    db.session.add(occurrence)
    if action == 'record':
        model = Income if item.kind == 'income' else Transaction
        label = {'source': item.label} if item.kind == 'income' else {'category': item.label}
        created = model(user_id=item.user_id, account_id=item.account_id, amount=item.amount,
                        date=due, payment_method=item.payment_method, notes=item.title, **label)
        db.session.add(created)
        db.session.flush()
        # AUDIT-R2: durable linkage (analytics joins through this).
        occurrence.entry_id = created.id
        occurrence.entry_kind = item.kind
        from entry_changes import record_change, snapshot
        record_change(item.user_id, item.kind, created.id, 'create', None,
                      snapshot(created, item.kind))
        if item.kind == 'expense':
            assert_pocket_capacity(item.user_id, item.account_id, due)
    return True


def _process_automatic(user_id):
    """Materialize due occurrences for automatic schedules (capped).

    AUDIT-R1: a capacity-blocked occurrence stops that schedule's
    catch-up (next_due stays pinned at the blocked occurrence) and
    never raises out of the batch — earlier materializations in the
    same batch are committed by the caller as usual."""
    today = date.today()
    items = Schedule.query.filter_by(user_id=user_id, active=True, mode='automatic').all()
    processed = 0
    for item in items:
        item = Schedule.query.filter_by(id=item.id, user_id=user_id).with_for_update().first()
        if item is None:
            continue
        count = 0
        while item.active and item.next_due <= today and count < AUTOMATIC_CATCHUP_LIMIT:
            try:
                if not _materialize(item, item.next_due, 'record'):
                    break
            except PocketCapacityError:
                break
            except (OverflowError, ValueError):
                break
            count += 1
            processed += 1
            db.session.refresh(item)
    return processed


@schedules_bp.get('/schedules')
@jwt_required()
def list_schedules():
    user_id = get_jwt_identity()
    items = Schedule.query.filter_by(user_id=user_id).order_by(Schedule.next_due, Schedule.id).all()
    today = date.today()
    reminders = [item.id for item in items
                 if item.mode == 'reminder' and item.active and item.next_due <= today]
    return jsonify(schedules=[serialize(item) for item in items], today=today.isoformat(),
                   reminderScheduleIds=reminders)


@schedules_bp.post('/schedules/process-due')
@jwt_required()
def process_due():
    # Financial writes must be CSRF-protected; GET remains read-only.
    try:
        processed = _process_automatic(get_jwt_identity())
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify(error='Schedules changed. Refresh and retry.'), 409
    return jsonify(processed=processed)


@schedules_bp.post('/schedules')
@jwt_required()
def create_schedule():
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error='Expected a schedule'), 400
    try:
        for key, length in (('title', 100), ('label', 100), ('paymentMethod', 50)):
            if not isinstance(data.get(key), str) or not 1 <= len(data[key].strip()) <= length:
                raise ValueError('Enter a title, category or source, and payment method')
        if data.get('kind') not in ('income', 'expense') or data.get('frequency') not in ('weekly', 'monthly', 'yearly'):
            raise ValueError('Choose a valid type and frequency')
        mode = data.get('mode', 'confirm')
        if mode not in MODES:
            raise ValueError('Choose confirm, reminder, or automatic recording')
        is_subscription = data.get('isSubscription', False)
        if type(is_subscription) is not bool:
            raise ValueError('Subscription flag must be true or false')
        if is_subscription and data.get('kind') != 'expense':
            raise ValueError('Only expense schedules can be subscriptions')
        due = date.fromisoformat(data.get('nextDue', ''))
        if due.year > 9997:
            raise ValueError('Choose a date before year 9998')
        item = Schedule(user_id=get_jwt_identity(), title=data['title'].strip(),
                        kind=data['kind'], amount=positive_amount(data.get('amount')),
                        label=data['label'].strip(), payment_method=data['paymentMethod'].strip(),
                        account_id=owned_account_id(get_jwt_identity(), data.get('accountId')),
                        frequency=data['frequency'], anchor_date=due, next_due=due, active=True,
                        mode=mode, is_subscription=is_subscription)
    except (TypeError, ValueError) as error:
        return jsonify(error=str(error)), 400
    db.session.add(item)
    db.session.commit()
    return jsonify(serialize(item)), 201


@schedules_bp.patch('/schedules/<int:schedule_id>')
@jwt_required()
def pause_schedule(schedule_id):
    item = Schedule.query.filter_by(id=schedule_id, user_id=get_jwt_identity()).with_for_update().first_or_404()
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error='Expected a schedule update'), 400
    if 'active' in data:
        if type(data.get('active')) is not bool:
            return jsonify(error='Supply an active status'), 400
        item.active = data['active']
    if 'mode' in data:
        if data.get('mode') not in MODES:
            return jsonify(error='Choose confirm, reminder, or automatic recording'), 400
        item.mode = data['mode']
    if 'isSubscription' in data:
        if type(data.get('isSubscription')) is not bool:
            return jsonify(error='Subscription flag must be true or false'), 400
        if data['isSubscription'] and item.kind != 'expense':
            return jsonify(error='Only expense schedules can be subscriptions'), 400
        item.is_subscription = data['isSubscription']
    if not any(key in data for key in ('active', 'mode', 'isSubscription')):
        return jsonify(error='Supply an active status, mode, or subscription flag'), 400
    db.session.commit()
    return jsonify(serialize(item))


@schedules_bp.post('/schedules/<int:schedule_id>/occurrences')
@jwt_required()
def process_occurrence(schedule_id):
    data = request.get_json()
    if not isinstance(data, dict) or data.get('action') not in ('record', 'skip'):
        return jsonify(error='Choose record or skip'), 400
    try:
        due = date.fromisoformat(data.get('dueDate', ''))
    except (TypeError, ValueError):
        return jsonify(error='Supply the due date shown on the schedule'), 400
    item = Schedule.query.filter_by(id=schedule_id, user_id=get_jwt_identity()).with_for_update().first_or_404()
    existing = ScheduleOccurrence.query.filter_by(schedule_id=item.id, due_date=due).first()
    if existing:
        return jsonify(action=existing.action, message='Occurrence already processed'), 200
    if not item.active or due != item.next_due or due > date.today():
        return jsonify(error='This occurrence is paused, future-dated, or has changed. Refresh the schedules.'), 409
    try:
        following = next_date(due, item.frequency, item.anchor_date)
    except (ValueError, OverflowError):
        return jsonify(error='The schedule has reached its supported date limit'), 400

    try:
        if not _materialize(item, due, data['action']):
            db.session.rollback()
            return jsonify(error='Schedule changed. Refresh and try again.'), 409
    except PocketCapacityError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 409
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify(error='Occurrence already changed. Refresh the schedules.'), 409
    return jsonify(action=data['action'], nextDue=following.isoformat()), 201
