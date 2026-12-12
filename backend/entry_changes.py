"""Checkpoint 2.7: entry change history + undo for income/expense entries.

Every create/update/delete appends an EntryChange snapshot pair. Undo is
a compensating change (action='undo', undoes_change_id set) that applies
the inverse of its target without rewriting existing history:

- undo(create)  -> delete the entry (409 if it gained refunds since)
- undo(update)  -> restore the before snapshot onto the live entry
- undo(delete)  -> re-insert the before snapshot under its original id

An already-undone change cannot be undone again (409), and undoing an
undo is refused — walk back explicitly via the visible history instead.
Snapshots serialize money as exact two-decimal strings (never float).
"""
import json
from datetime import date, datetime
from decimal import Decimal

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from extensions import db
from models import Account, EntryChange, Income, Transaction, User

entry_changes_bp = Blueprint('entry_changes', __name__)


def _money(value):
    return format(value, '.2f') if isinstance(value, Decimal) else value


def snapshot(item, kind):
    base = dict(
        id=item.id, accountId=item.account_id, amount=_money(item.amount),
        date=item.date.isoformat(), paymentMethod=item.payment_method,
        notes=item.notes, otherSource=item.other_source,
    )
    if kind == 'income':
        base['source'] = item.source
    else:
        base['category'] = item.category
        base['refundOf'] = item.refund_of
        base['cardId'] = item.card_id
    return base


def record_change(user_id, kind, entry_id, action, before, after, undoes_change_id=None):
    change = EntryChange(
        user_id=user_id, entry_kind=kind, entry_id=entry_id, action=action,
        before_json=json.dumps(before) if before is not None else None,
        after_json=json.dumps(after) if after is not None else None,
        undoes_change_id=undoes_change_id,
    )
    db.session.add(change)
    db.session.flush()
    return change


def _model_for(kind):
    return Income if kind == 'income' else Transaction


def _apply_snapshot(item, kind, snap):
    item.account_id = snap.get('accountId')
    item.amount = Decimal(str(snap['amount']))
    item.date = date.fromisoformat(snap['date'])
    item.payment_method = snap.get('paymentMethod')
    item.notes = snap.get('notes')
    item.other_source = snap.get('otherSource')
    if kind == 'income':
        item.source = snap.get('source')
    else:
        item.category = snap.get('category')
        item.refund_of = snap.get('refundOf')
        item.card_id = snap.get('cardId')


@entry_changes_bp.get('/entry-changes')
@jwt_required()
def list_entry_changes():
    user_id = get_jwt_identity()
    try:
        page = int(request.args.get('page', 1))
    except ValueError:
        return jsonify(error='Invalid page'), 400
    if not 1 <= page <= 100_000:
        return jsonify(error='Invalid page'), 400
    query = EntryChange.query.filter_by(user_id=user_id)
    kind = request.args.get('kind', '')
    entry_id = request.args.get('entryId', '')
    if kind:
        if kind not in ('income', 'expense'):
            return jsonify(error='Invalid entry kind'), 400
        query = query.filter_by(entry_kind=kind)
    if entry_id:
        try:
            query = query.filter_by(entry_id=int(entry_id))
        except ValueError:
            return jsonify(error='Invalid entry id'), 400
    total = query.count()
    rows = (query.order_by(EntryChange.created_at.desc(), EntryChange.id.desc())
            .offset((page - 1) * 25).limit(26).all())
    items = []
    for change in rows[:25]:
        items.append(dict(
            id=change.id, kind=change.entry_kind, entryId=change.entry_id,
            action=change.action, undoesChangeId=change.undoes_change_id,
            before=json.loads(change.before_json) if change.before_json else None,
            after=json.loads(change.after_json) if change.after_json else None,
            createdAt=change.created_at.isoformat() if change.created_at else None,
        ))
    return jsonify(items=items, total=total, page=page, hasMore=len(rows) > 25)


@entry_changes_bp.post('/entry-changes/<int:change_id>/undo')
@jwt_required()
def undo_entry_change(change_id):
    user_id = get_jwt_identity()
    User.query.filter_by(id=user_id).with_for_update().first()
    change = EntryChange.query.filter_by(id=change_id, user_id=user_id).first()
    if change is None:
        return jsonify(error='Change not found'), 404
    if change.action == 'undo':
        return jsonify(error='An undo cannot itself be undone. Use the newer history entries instead.'), 400
    already = EntryChange.query.filter_by(user_id=user_id, undoes_change_id=change.id).first()
    if already is not None:
        return jsonify(error='This change has already been undone.'), 409

    kind = change.entry_kind
    model = _model_for(kind)
    before = json.loads(change.before_json) if change.before_json else None
    after = json.loads(change.after_json) if change.after_json else None
    current = model.query.filter_by(id=change.entry_id, user_id=user_id).first()

    # Undo must not bypass later edits or approved allocation invariants.
    if kind == 'income':
        from allocations import approved_allocation_for
        if approved_allocation_for(user_id, change.entry_id):
            return jsonify(error='Approved allocation prevents undoing this income.'), 409
    if current is not None and after is not None and snapshot(current, kind) != after:
        return jsonify(error='Entry has changed since this operation; undo newer changes first.'), 409
    if kind == 'expense':
        if (before and (before.get('refundOf') or before.get('cardId'))) or (
                current and (current.refund_of or current.card_id)):
            return jsonify(error='Linked card/refund entries require explicit correction, not undo.'), 409
        if Transaction.query.filter_by(user_id=user_id, refund_of=change.entry_id).first():
            return jsonify(error='Remove linked refunds before undoing this expense.'), 409
    if before and before.get('accountId') is not None and not Account.query.filter_by(
            id=before['accountId'], user_id=user_id).first():
        return jsonify(error='The original account no longer exists.'), 409

    try:
        if change.action == 'create':
            if current is None:
                return jsonify(error='This entry no longer exists.'), 409
            if kind == 'expense' and Transaction.query.filter_by(
                    user_id=user_id, refund_of=current.id).first():
                return jsonify(error='This expense has refunds. Delete its refunds first.'), 409
            snap_before = snapshot(current, kind)
            db.session.delete(current)
            db.session.flush()
            record_change(user_id, kind, change.entry_id, 'undo', snap_before, None,
                          undoes_change_id=change.id)
        elif change.action == 'update':
            if current is None:
                return jsonify(error='This entry no longer exists; undo its deletion instead.'), 409
            if before is None:
                return jsonify(error='No earlier state recorded for this change.'), 409
            snap_before = snapshot(current, kind)
            _apply_snapshot(current, kind, before)
            db.session.flush()
            record_change(user_id, kind, change.entry_id, 'undo', snap_before,
                          snapshot(current, kind), undoes_change_id=change.id)
        elif change.action == 'delete':
            if current is not None:
                return jsonify(error='This entry already exists.'), 409
            if before is None:
                return jsonify(error='No deleted state recorded for this change.'), 409
            restored = model(id=before['id'], user_id=user_id)
            _apply_snapshot(restored, kind, before)
            db.session.add(restored)
            db.session.flush()
            record_change(user_id, kind, change.entry_id, 'undo', None,
                          snapshot(restored, kind), undoes_change_id=change.id)
        else:  # pragma: no cover - unknown stored action
            return jsonify(error='Unknown change action.'), 400
        db.session.commit()
    except Exception:
        db.session.rollback()
        return jsonify(error='Could not undo this change'), 500
    return jsonify(message='Change undone', kind=kind, entryId=change.entry_id)


@entry_changes_bp.get('/entries/<kind>/<int:entry_id>/changes')
@jwt_required()
def entry_change_history(kind, entry_id):
    if kind not in ('income', 'expense'):
        return jsonify(error='Invalid entry kind'), 400
    user_id = get_jwt_identity()
    rows = (EntryChange.query.filter_by(user_id=user_id, entry_kind=kind, entry_id=entry_id)
            .order_by(EntryChange.created_at.desc(), EntryChange.id.desc()).all())
    return jsonify(items=[dict(
        id=c.id, action=c.action, undoesChangeId=c.undoes_change_id,
        before=json.loads(c.before_json) if c.before_json else None,
        after=json.loads(c.after_json) if c.after_json else None,
        createdAt=c.created_at.isoformat() if c.created_at else None,
    ) for c in rows])
