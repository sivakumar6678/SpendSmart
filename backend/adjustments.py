"""Phase 2.3 remainder (user decision 2026-12-12): adjustments.

A signed balance-only correction on one account (positive adds money,
negative removes). Adjustments NEVER enter income/expense totals,
budgets or analytics — they only move the derived account balance,
like transfers and loan principal (Module 01 safeguards). Notes are
required (the reason for the correction). Full entry parity: create/
edit/delete are audited via entry_changes (kind 'adjustment') with
undo, and pocket capacity is proved on every write (AUDIT-R1).
"""
from datetime import date

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from accounts import PocketCapacityError, assert_pocket_capacity, owned_account_id
from entry_changes import record_change, snapshot
from extensions import db
from models import Adjustment, User
from money import finite_amount

adjustments_bp = Blueprint('adjustments', __name__)


def _view(item):
    return dict(id=item.id, accountId=item.account_id, amount=item.amount,
                date=item.date.isoformat(), notes=item.notes)


def _signed_amount(raw):
    amount = finite_amount(raw)
    if amount == 0:
        raise ValueError('Adjustment amount cannot be zero')
    return amount


@adjustments_bp.post('/adjustments', defaults={'adjustment_id': None})
@adjustments_bp.put('/adjustments/<int:adjustment_id>')
@jwt_required()
def save_adjustment(adjustment_id):
    user_id = get_jwt_identity()
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error='Expected an adjustment object'), 400
    item = None
    if adjustment_id is not None:
        item = Adjustment.query.filter_by(id=adjustment_id, user_id=user_id).first_or_404()
    try:
        amount = _signed_amount(data.get('amount', item.amount if item else None))
        adj_date = date.fromisoformat(data.get('date', item.date.isoformat() if item else ''))
        account_id = owned_account_id(
            user_id, data.get('accountId', item.account_id if item else None))
        notes = data.get('notes', item.notes if item else '')
        if not isinstance(notes, str) or not notes.strip():
            raise ValueError('Enter a reason for this adjustment')
        if len(notes) > 255:
            raise ValueError('Notes must be at most 255 characters')
    except (TypeError, ValueError) as error:
        return jsonify(error=str(error)), 400

    try:
        User.query.filter_by(id=user_id).with_for_update().first()
        if item is not None:
            item = Adjustment.query.filter_by(id=adjustment_id, user_id=user_id).with_for_update().first_or_404()
            before_snap = snapshot(item, 'adjustment')
            old_account, old_date = item.account_id, item.date
        else:
            before_snap = None
            item = Adjustment(user_id=user_id)
        item.account_id, item.amount = account_id, amount
        item.date, item.notes = adj_date, notes.strip()
        db.session.add(item)
        db.session.flush()
        record_change(user_id, 'adjustment', item.id,
                      'create' if adjustment_id is None else 'update',
                      before_snap, snapshot(item, 'adjustment'))
        assert_pocket_capacity(user_id, account_id, adj_date)
        if adjustment_id is not None:
            assert_pocket_capacity(user_id, old_account, old_date)
        db.session.commit()
    except PocketCapacityError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 409
    return jsonify(_view(item)), 200 if adjustment_id is not None else 201


@adjustments_bp.delete('/adjustments/<int:adjustment_id>')
@jwt_required()
def delete_adjustment(adjustment_id):
    user_id = get_jwt_identity()
    try:
        User.query.filter_by(id=user_id).with_for_update().first()
        item = Adjustment.query.filter_by(id=adjustment_id, user_id=user_id).first_or_404()
        before_snap = snapshot(item, 'adjustment')
        deleted_account, deleted_date = item.account_id, item.date
        db.session.delete(item)
        db.session.flush()
        record_change(user_id, 'adjustment', adjustment_id, 'delete', before_snap, None)
        # Deleting a positive adjustment lowers the balance.
        assert_pocket_capacity(user_id, deleted_account, deleted_date)
        db.session.commit()
    except PocketCapacityError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 409
    return jsonify(message='Adjustment deleted')


@adjustments_bp.get('/adjustments/filter')
@jwt_required()
def filter_adjustments():
    user_id = get_jwt_identity()
    query = Adjustment.query.filter_by(user_id=user_id)
    if request.args.get('accountId'):
        try:
            query = query.filter(Adjustment.account_id == int(request.args['accountId']))
        except ValueError:
            return jsonify(error='Enter a valid account id'), 400
    from routes import apply_pagination
    try:
        rows = apply_pagination(query.order_by(Adjustment.date.desc(), Adjustment.id.desc())).all()
    except ValueError as error:
        return jsonify(error=str(error)), 400
    return jsonify(adjustments=[_view(a) for a in rows]), 200


@adjustments_bp.get('/adjustments/<int:adjustment_id>')
@jwt_required()
def adjustment_detail(adjustment_id):
    item = Adjustment.query.filter_by(id=adjustment_id, user_id=get_jwt_identity()).first()
    if item is None:
        return jsonify(error='Adjustment not found'), 404
    return jsonify(_view(item))
