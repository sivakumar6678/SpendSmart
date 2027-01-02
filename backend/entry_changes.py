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

from accounts import PocketCapacityError, assert_pocket_capacity
from extensions import db
from models import (Account, AccountTransfer, Adjustment, CreditCardPayment,
                    EntryChange, Income, LoanRepayment, Transaction, User)

entry_changes_bp = Blueprint('entry_changes', __name__)


def _money(value):
    return format(value, '.2f') if isinstance(value, Decimal) else value


def movement_snapshot(item, kind):
    """Phase 2.7 completion: full-row snapshots for movement kinds."""
    if kind == 'loan_repayment':
        # LoanRepayment has no single amount column: total = principal +
        # interest (snapshot-compare key); apply restores the split.
        total = item.principal_amount + item.interest_amount
        return dict(id=item.id, amount=_money(total), date=item.date.isoformat(),
                    loanId=item.loan_id, accountId=item.account_id,
                    principalAmount=_money(item.principal_amount),
                    interestAmount=_money(item.interest_amount))
    base = dict(id=item.id, amount=_money(item.amount), date=item.date.isoformat())
    if kind == 'transfer':
        base.update(fromAccountId=item.from_account_id, toAccountId=item.to_account_id)
    elif kind in ('card_payment', 'emi_payment'):
        base.update(cardId=item.card_id, accountId=item.account_id,
                    emiPlanId=item.emi_plan_id)
    return base


MOVEMENT_KINDS = ('transfer', 'card_payment', 'loan_repayment', 'emi_payment')


def snapshot(item, kind):
    if kind in MOVEMENT_KINDS:
        return movement_snapshot(item, kind)
    if kind == 'adjustment':
        # Phase 2.3 remainder: adjustments have no payment method,
        # source/category, subcategory or tags.
        return dict(
            id=item.id, accountId=item.account_id, amount=_money(item.amount),
            date=item.date.isoformat(), notes=item.notes,
        )
    base = dict(
        id=item.id, accountId=item.account_id, amount=_money(item.amount),
        date=item.date.isoformat(), paymentMethod=item.payment_method,
        notes=item.notes, otherSource=item.other_source,
        # Phase 2.2: taxonomy travels with snapshots so undo restores it.
        subcategoryId=getattr(item, 'subcategory_id', None),
    )
    if kind == 'income':
        base['source'] = item.source
    else:
        base['category'] = item.category
        base['refundOf'] = item.refund_of
        if item.loan_fee_id:
            base['loanFeeId'] = item.loan_fee_id
        base['cardId'] = item.card_id
    # Tag names (resolved live; undo re-links by name via taxonomy).
    # Adjustments carry no tags.
    if kind != 'adjustment':
        try:
            from taxonomy import tags_for
            from models import Income as _Income, Transaction as _Transaction
            base['tags'] = tags_for(item.user_id, _Income if kind == 'income' else _Transaction, item.id)
        except Exception:
            base['tags'] = []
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
    if kind == 'adjustment':
        return Adjustment
    if kind == 'transfer':
        return AccountTransfer
    if kind in ('card_payment', 'emi_payment'):
        return CreditCardPayment
    if kind == 'loan_repayment':
        return LoanRepayment
    return Income if kind == 'income' else Transaction


def _apply_snapshot(item, kind, snap):
    # LoanRepayment has no amount column (split restored below).
    if kind != 'loan_repayment':
        item.amount = Decimal(str(snap['amount']))
    item.date = date.fromisoformat(snap['date'])
    if kind in MOVEMENT_KINDS:
        if kind == 'transfer':
            item.from_account_id = snap.get('fromAccountId')
            item.to_account_id = snap.get('toAccountId')
        elif kind == 'loan_repayment':
            item.loan_id = snap.get('loanId')
            item.account_id = snap.get('accountId')
            item.principal_amount = Decimal(str(snap['principalAmount']))
            item.interest_amount = Decimal(str(snap['interestAmount']))
        else:  # card_payment / emi_payment
            item.card_id = snap.get('cardId')
            item.account_id = snap.get('accountId')
            item.emi_plan_id = snap.get('emiPlanId')
        return
    item.account_id = snap.get('accountId')
    item.notes = snap.get('notes')
    if kind == 'adjustment':
        return
    item.payment_method = snap.get('paymentMethod')
    item.other_source = snap.get('otherSource')
    # Phase 2.2: restore subcategory if the snapshot carries one that
    # still exists for this user; tag re-linking happens after flush
    # in undo (sync_entry_tags needs the flushed entry id).
    item.subcategory_id = snap.get('subcategoryId')
    if kind == 'income':
        item.source = snap.get('source')
    else:
        item.category = snap.get('category')
        item.refund_of = snap.get('refundOf')
        item.loan_fee_id = snap.get('loanFeeId')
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
        if kind not in ('income', 'expense', 'adjustment') + MOVEMENT_KINDS:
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
        # Phase 2.7 completion (user decision 2026-12-12): invariant-safe
        # compensation instead of blanket refusal.
        # - Refunds: undoable like ordinary entries (delete/update/restore
        #   re-validates the refund cap against the live original below).
        # - Card charges: undoable when safe (no EMI plan references the
        #   charge; restored amounts re-validate the credit limit).
        # - An expense WITH refunds still cannot be undone/deleted out
        #   from under its refunds (existing rule).
        if before and before.get('refundOf'):
            original = Transaction.query.filter_by(
                id=before['refundOf'], user_id=user_id).first()
            if original is None:
                return jsonify(error='The original expense no longer exists.'), 409
            others = db.session.query(db.func.sum(Transaction.amount)).filter(
                Transaction.user_id == user_id,
                Transaction.refund_of == original.id,
                Transaction.id != change.entry_id).scalar()
            if (others or 0) + Decimal(str(before['amount'])) > original.amount:
                return jsonify(error='Restoring this refund would exceed the refundable amount.'), 409
        if current is not None and current.card_id:
            from models import CreditCard as _CC, EmiPlan as _EP
            if _EP.query.filter_by(transaction_id=current.id).first():
                return jsonify(error='This charge is converted to an EMI plan. Remove the plan first.'), 409
            if current.refund_of is None and before:
                from accounts import _card_totals as _ct
                card = _CC.query.filter_by(id=current.card_id, user_id=user_id).first()
                if card is not None:
                    charges_now, payments_now = _ct(user_id, card)
                    restored = charges_now - payments_now - current.amount + Decimal(str(before['amount']))
                    if restored > card.credit_limit:
                        return jsonify(error='Restoring this charge would exceed the credit limit.'), 409
        if Transaction.query.filter_by(user_id=user_id, refund_of=change.entry_id).first():
            return jsonify(error='Remove linked refunds before undoing this expense.'), 409
    if before and before.get('accountId') is not None and not Account.query.filter_by(
            id=before['accountId'], user_id=user_id).first():
        return jsonify(error='The original account no longer exists.'), 409
    if before and before.get('loanFeeId'):
        from models import Loan
        if not Loan.query.filter_by(id=before['loanFeeId'], user_id=user_id).first():
            return jsonify(error='The original loan no longer exists.'), 409
    if before and before.get('cardId'):
        from models import CreditCard
        if not CreditCard.query.filter_by(id=before['cardId'], user_id=user_id).first():
            return jsonify(error='The original card no longer exists.'), 409
    # Phase 2.7 completion: movement-specific invariant checks.
    if kind == 'transfer' and before:
        for key in ('fromAccountId', 'toAccountId'):
            if before.get(key) is not None and not Account.query.filter_by(
                    id=before[key], user_id=user_id).first():
                return jsonify(error='The original account no longer exists.'), 409
    if kind == 'loan_repayment' and before and change.action == 'delete':
        from accounts import _loan_totals as _lt
        from models import Loan as _Loan
        loan = _Loan.query.filter_by(id=before.get('loanId'), user_id=user_id).first()
        if loan is None:
            return jsonify(error='The original loan no longer exists.'), 409
        repaid_principal, _ = _lt(user_id, loan)
        if repaid_principal + Decimal(str(before['principalAmount'])) > loan.principal_amount:
            return jsonify(error='Restoring this repayment would exceed the outstanding principal.'), 409
    if kind in ('card_payment', 'emi_payment') and before:
        from models import CreditCard as _CC2
        if not _CC2.query.filter_by(id=before.get('cardId'), user_id=user_id).first():
            return jsonify(error='The original card no longer exists.'), 409

    try:
        if change.action == 'create':
            if current is None:
                return jsonify(error='This entry no longer exists.'), 409
            if kind == 'expense' and Transaction.query.filter_by(
                    user_id=user_id, refund_of=current.id).first():
                return jsonify(error='This expense has refunds. Delete its refunds first.'), 409
            if kind == 'card_payment':
                from models import PlannedExpense
                plan = PlannedExpense.query.filter_by(
                    user_id=user_id, card_payment_id=current.id, card_id=current.card_id).with_for_update().one_or_none()
                if plan:
                    if PlannedExpense.query.filter_by(user_id=user_id, card_id=current.card_id,
                                                      status='planned').first():
                        return jsonify(error='Cancel the newer payment plan before undoing this payment.'), 409
                    plan.card_payment_id = None
                    plan.status = 'planned'
                    db.session.flush()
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
            # Phase 2.2: restore tag links from the snapshot.
            if kind in ('income', 'expense'):
                from taxonomy import sync_entry_tags
                from models import IncomeTag as _IT, TransactionTag as _TT
                sync_entry_tags(user_id, model, _IT if kind == 'income' else _TT,
                                current.id, before.get('tags') or [])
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
            if kind in ('income', 'expense'):
                from taxonomy import sync_entry_tags
                from models import IncomeTag as _IT2, TransactionTag as _TT2
                sync_entry_tags(user_id, model, _IT2 if kind == 'income' else _TT2,
                                restored.id, before.get('tags') or [])
            record_change(user_id, kind, change.entry_id, 'undo', None,
                          snapshot(restored, kind), undoes_change_id=change.id)
        else:  # pragma: no cover - unknown stored action
            return jsonify(error='Unknown change action.'), 400
        from accounts import assert_card_capacity
        for state in (before, after):
            if state:
                assert_card_capacity(user_id, state.get('cardId'), date.fromisoformat(state['date']))
        # AUDIT-R1: undo is a balance mutation like any other — under
        # the user-row lock already held, prove pocket capacity on every
        # account this undo touches (unchanged `current` posture, the
        # restored snapshot, and — for undo-create of income — the
        # account the income is being removed from).
        from datetime import date as _date
        if before:
            assert_pocket_capacity(user_id, before.get('accountId'),
                                   _date.fromisoformat(before['date']) if before.get('date') else None)
            if kind == 'transfer':
                # Both legs of a transfer count (destination loses funds
                # on undo-create / gains on undo-delete — prove both).
                assert_pocket_capacity(user_id, before.get('fromAccountId'),
                                       _date.fromisoformat(before['date']) if before.get('date') else None)
                assert_pocket_capacity(user_id, before.get('toAccountId'),
                                       _date.fromisoformat(before['date']) if before.get('date') else None)
        if after and change.action == 'update':
            assert_pocket_capacity(user_id, after.get('accountId'), _date.fromisoformat(after['date']))
            if kind == 'transfer':
                assert_pocket_capacity(user_id, after['toAccountId'], _date.fromisoformat(after['date']))
        if current is not None and change.action != 'delete':
            assert_pocket_capacity(user_id, getattr(current, 'account_id', None), current.date)
            if kind == 'transfer':
                assert_pocket_capacity(user_id, current.from_account_id, current.date)
                assert_pocket_capacity(user_id, current.to_account_id, current.date)
        if change.action == 'create' and current is not None:
            # current was deleted above; its account_id may be expired
            # after flush, so read from the snap_before recorded earlier.
            assert_pocket_capacity(user_id, snap_before.get('accountId'),
                                   _date.fromisoformat(snap_before['date']) if snap_before.get('date') else None)
        db.session.commit()
    except PocketCapacityError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 409
    except Exception:
        db.session.rollback()
        return jsonify(error='Could not undo this change'), 500
    return jsonify(message='Change undone', kind=kind, entryId=change.entry_id)


@entry_changes_bp.get('/entries/<kind>/<int:entry_id>/changes')
@jwt_required()
def entry_change_history(kind, entry_id):
    if kind not in ('income', 'expense', 'adjustment') + MOVEMENT_KINDS:
        return jsonify(error='Invalid entry kind'), 400
    user_id = get_jwt_identity()
    from routes import apply_pagination
    query = EntryChange.query.filter_by(user_id=user_id, entry_kind=kind, entry_id=entry_id)
    try:
        rows = apply_pagination(query.order_by(EntryChange.created_at.desc(), EntryChange.id.desc())).all()
    except ValueError as error:
        return jsonify(error=str(error)), 400
    truncated = int(request.args.get('offset', 0)) + len(rows) < query.count()
    return jsonify(items=[dict(
        id=c.id, action=c.action, undoesChangeId=c.undoes_change_id,
        before=json.loads(c.before_json) if c.before_json else None,
        after=json.loads(c.after_json) if c.after_json else None,
        createdAt=c.created_at.isoformat() if c.created_at else None,
    ) for c in rows], truncated=truncated)
