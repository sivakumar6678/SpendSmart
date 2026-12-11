from calendar import monthrange
from datetime import date, timedelta

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy.exc import IntegrityError

from accounts import owned_account_id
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


def serialize(item):
    return dict(id=item.id, title=item.title, kind=item.kind, amount=item.amount,
                label=item.label, paymentMethod=item.payment_method, accountId=item.account_id,
                frequency=item.frequency, nextDue=item.next_due.isoformat(), active=item.active)


@schedules_bp.get('/schedules')
@jwt_required()
def list_schedules():
    items = Schedule.query.filter_by(user_id=get_jwt_identity()).order_by(Schedule.next_due, Schedule.id).all()
    return jsonify(schedules=[serialize(item) for item in items], today=date.today().isoformat())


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
        due = date.fromisoformat(data.get('nextDue', ''))
        if due.year > 9997:
            raise ValueError('Choose a date before year 9998')
        item = Schedule(user_id=get_jwt_identity(), title=data['title'].strip(),
                        kind=data['kind'], amount=positive_amount(data.get('amount')),
                        label=data['label'].strip(), payment_method=data['paymentMethod'].strip(),
                        account_id=owned_account_id(get_jwt_identity(), data.get('accountId')),
                        frequency=data['frequency'], anchor_date=due, next_due=due, active=True)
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
    if not isinstance(data, dict) or type(data.get('active')) is not bool:
        return jsonify(error='Supply an active status'), 400
    item.active = data['active']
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

    # Compare-and-set also prevents stale requests on databases without row locks.
    changed = Schedule.query.filter_by(id=item.id, next_due=due, active=True).update(
        {Schedule.next_due: following}, synchronize_session=False)
    if changed != 1:
        db.session.rollback()
        return jsonify(error='Schedule changed. Refresh and try again.'), 409
    db.session.add(ScheduleOccurrence(schedule_id=item.id, due_date=due, action=data['action']))
    if data['action'] == 'record':
        model = Income if item.kind == 'income' else Transaction
        label = {'source': item.label} if item.kind == 'income' else {'category': item.label}
        db.session.add(model(user_id=item.user_id, account_id=item.account_id, amount=item.amount,
                             date=due, payment_method=item.payment_method, notes=item.title, **label))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify(error='Occurrence already changed. Refresh the schedules.'), 409
    return jsonify(action=data['action'], nextDue=following.isoformat()), 201
