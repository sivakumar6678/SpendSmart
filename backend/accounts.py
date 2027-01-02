from datetime import date, timedelta
from calendar import monthrange
from decimal import Decimal

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from extensions import db
from models import (Account, AccountTransfer, Adjustment, CreditCard, CreditCardPayment,
                    EmiPlan, Income, Loan, LoanRepayment, SavingsPocket, Transaction, User)
from money import ZERO_MONEY, finite_amount, nonnegative_amount, positive_amount

accounts_bp = Blueprint('accounts', __name__)


class PocketCapacityError(ValueError):
    """AUDIT-R1: a write would leave an account's pocket reservations
    above its balance. The write must be rejected atomically (409) with
    no partial effects; reserved money is released only explicitly by
    editing the pocket itself."""


INTEREST_LABEL = 'Interest'
LOAN_METHOD = 'Loan'


def owned_account_id(user_id, value):
    if value in (None, ''):
        return None
    if type(value) is not int or Account.query.filter_by(id=value, user_id=user_id).first() is None:
        raise ValueError('Choose an account you own')
    return value


def sums(model, account_column, user_id, as_of):
    # Checkpoint 2.3: refund expenses count negative so account balances
    # are restored by refunds instead of double-counting them as spend.
    if model is Transaction:
        from sqlalchemy import case
        amount = case((Transaction.refund_of.isnot(None), -Transaction.amount),
                      else_=Transaction.amount)
    else:
        amount = model.amount
    return dict(db.session.query(account_column, db.func.sum(amount)).filter(
        model.user_id == user_id, model.date <= as_of
    ).group_by(account_column).all())


def _pocket_view(pocket):
    return dict(id=pocket.id, accountId=pocket.account_id, name=pocket.name,
                reservedAmount=pocket.reserved_amount)


def _account_balances(user_id, today):
    income = sums(Income, Income.account_id, user_id, today)
    expense = sums(Transaction, Transaction.account_id, user_id, today)
    incoming = sums(AccountTransfer, AccountTransfer.to_account_id, user_id, today)
    outgoing = sums(AccountTransfer, AccountTransfer.from_account_id, user_id, today)
    # Checkpoint 2.5: card settlements debit the funding account here
    # (balance derivation only — payments are never expense sums).
    card_payments = dict(db.session.query(
        CreditCardPayment.account_id, db.func.sum(CreditCardPayment.amount)
    ).filter(CreditCardPayment.user_id == user_id,
             CreditCardPayment.date <= today).group_by(CreditCardPayment.account_id).all())
    # Checkpoint 2.6: loan movements adjust the linked account's derived
    # balance only (never income/expense totals):
    #   borrowed: +principal at start, -(principal+interest) per repayment
    #   lent:     -principal at start, +(principal+interest) per repayment
    from sqlalchemy import case as _case
    loan_principal = dict(db.session.query(
        Loan.account_id,
        db.func.sum(_case((Loan.direction == 'lent', -Loan.principal_amount),
                          else_=Loan.principal_amount)),
    ).filter(Loan.user_id == user_id, Loan.account_id.isnot(None),
             Loan.start_date <= today).group_by(Loan.account_id).all())
    loan_flows = dict(db.session.query(
        LoanRepayment.account_id,
        db.func.sum(_case((Loan.direction == 'lent', 1), else_=-1)
                    * (LoanRepayment.principal_amount + LoanRepayment.interest_amount)),
    ).join(Loan, Loan.id == LoanRepayment.loan_id).filter(
        LoanRepayment.user_id == user_id, LoanRepayment.date <= today,
    ).group_by(LoanRepayment.account_id).all())
    # Phase 2.3 remainder (user decision 2026-12-12): signed balance-only
    # adjustments move derived balances; never income/expense totals.
    adjustment_flows = dict(db.session.query(
        Adjustment.account_id, db.func.sum(Adjustment.amount)
    ).filter(Adjustment.user_id == user_id,
             Adjustment.date <= today).group_by(Adjustment.account_id).all())
    balances = {}
    for item in Account.query.filter_by(user_id=user_id).order_by(Account.id):
        balances[item.id] = (item.opening_balance + income.get(item.id, 0) - expense.get(item.id, 0)
                             + incoming.get(item.id, 0) - outgoing.get(item.id, 0)
                             - card_payments.get(item.id, ZERO_MONEY)
                             + loan_principal.get(item.id, ZERO_MONEY)
                             + loan_flows.get(item.id, ZERO_MONEY)
                             + adjustment_flows.get(item.id, ZERO_MONEY))
    return balances


def account_snapshot(user_id, today):
    # Checkpoint 2.4: per-account reserved totals (pockets never move
    # money; they only tell how much of a balance is already earmarked).
    reserved_by_account = dict(db.session.query(
        SavingsPocket.account_id, db.func.sum(SavingsPocket.reserved_amount)
    ).filter(SavingsPocket.user_id == user_id).group_by(SavingsPocket.account_id).all())
    # Reuse the shared derivation so list balances match pocket guards.
    derived = _account_balances(user_id, today)
    accounts = []
    for item in Account.query.filter_by(user_id=user_id).order_by(Account.id):
        balance = derived.get(item.id, ZERO_MONEY)
        reserved = reserved_by_account.get(item.id, ZERO_MONEY)
        accounts.append({
            'id': item.id, 'name': item.name, 'kind': item.kind,
            'openingBalance': item.opening_balance, 'balance': balance,
            'reservedBalance': reserved, 'availableAccountBalance': balance - reserved,
        })
    return accounts


def available_funds(accounts):
    # Negative spending accounts reduce the total, including in simulations.
    return sum((item['availableAccountBalance'] for item in accounts
                if item['kind'] != 'savings'), ZERO_MONEY)


def _transfer_rows(user_id):
    return AccountTransfer.query.filter_by(user_id=user_id).order_by(
        AccountTransfer.date.desc(), AccountTransfer.id.desc())


def _transfer_view(item):
    return dict(id=item.id, fromAccountId=item.from_account_id, toAccountId=item.to_account_id,
                amount=item.amount, date=item.date.isoformat())


@accounts_bp.get('/account-transfers')
@jwt_required()
def list_transfers():
    from routes import apply_pagination
    try:
        rows = apply_pagination(_transfer_rows(get_jwt_identity())).all()
    except ValueError as error:
        return jsonify(error=str(error)), 400
    return jsonify(transfers=[_transfer_view(item) for item in rows])


@accounts_bp.get('/accounts')
@jwt_required()
def list_accounts():
    user_id = get_jwt_identity()
    today = date.today()
    income = sums(Income, Income.account_id, user_id, today)
    from routes import expense_amount
    unassigned_expense = db.session.query(db.func.sum(expense_amount())).filter(
        Transaction.user_id == user_id, Transaction.account_id.is_(None),
        Transaction.card_id.is_(None), Transaction.date <= today).scalar() or ZERO_MONEY
    accounts = account_snapshot(user_id, today)
    transfers = _transfer_rows(user_id).limit(30).all()
    pockets = [_pocket_view(p) for p in SavingsPocket.query.filter_by(user_id=user_id)
               .order_by(SavingsPocket.account_id, SavingsPocket.name).all()]
    total_reserved = sum((item['reservedBalance'] for item in accounts), ZERO_MONEY)
    return jsonify(
        accounts=accounts, transfers=[_transfer_view(item) for item in transfers], pockets=pockets,
        # Available spendable funds exclude savings accounts AND pocket
        # reservations; fullBalance is unchanged (money never double-counted).
        availableBalance=available_funds(accounts),
        reservedBalance=total_reserved,
        fullBalance=sum((item['balance'] for item in accounts), ZERO_MONEY),
        unassignedBalance=income.get(None, ZERO_MONEY) - unassigned_expense,
    )


@accounts_bp.post('/accounts', defaults={'account_id': None})
@accounts_bp.put('/accounts/<int:account_id>')
@jwt_required()
def create_account(account_id):
    User.query.filter_by(id=get_jwt_identity()).with_for_update().first()
    item = None
    if account_id is not None:
        item = Account.query.filter_by(id=account_id, user_id=get_jwt_identity()).first_or_404()
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error='Expected an account object'), 400
    name = data.get('name')
    kind = data.get('kind')
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80 or kind not in ('cash', 'bank', 'wallet', 'savings'):
        return jsonify(error='Enter an account name and select an account type'), 400
    try:
        amount = finite_amount(data.get('openingBalance', item.opening_balance if item else 0))
    except ValueError as error:
        return jsonify(error=str(error)), 400
    try:
        # AUDIT-R1: lowering an opening balance can underfund pockets.
        if item is None:
            item = Account(user_id=get_jwt_identity())
        item.name, item.kind, item.opening_balance = name.strip(), kind, amount
        db.session.add(item)
        db.session.flush()
        if account_id is not None:
            assert_pocket_capacity(get_jwt_identity(), item.id)
        db.session.commit()
    except PocketCapacityError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 409
    return jsonify(id=item.id), 200 if account_id is not None else 201


@accounts_bp.delete('/accounts/<int:account_id>')
@jwt_required()
def delete_account(account_id):
    user_id = get_jwt_identity()
    User.query.filter_by(id=user_id).with_for_update().first()
    account = Account.query.filter_by(id=account_id, user_id=user_id).first_or_404()
    # Preserve every linked financial record, including nullable references.
    for table in db.metadata.sorted_tables:
        for column in table.columns:
            if any(key.target_fullname == 'accounts.id' for key in column.foreign_keys):
                if db.session.execute(db.select(column).where(column == account_id).limit(1)).first():
                    db.session.rollback()
                    return jsonify(error='This account has linked records. Remove or move those records before deleting it.'), 409
    if account.opening_balance != ZERO_MONEY:
        db.session.rollback()
        return jsonify(error='Set the opening balance to zero before deleting this account.'), 409
    db.session.delete(account)
    db.session.commit()
    return jsonify(message='Account deleted')


@accounts_bp.post('/account-transfers', defaults={'transfer_id': None})
@accounts_bp.put('/account-transfers/<int:transfer_id>')
@jwt_required()
def create_transfer(transfer_id):
    user_id = get_jwt_identity()
    User.query.filter_by(id=user_id).with_for_update().first()
    item = None
    if transfer_id is not None:
        item = AccountTransfer.query.filter_by(id=transfer_id, user_id=user_id).first_or_404()
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error='Expected a transfer object'), 400
    try:
        source = owned_account_id(user_id, data.get('fromAccountId'))
        destination = owned_account_id(user_id, data.get('toAccountId'))
        if source is None or destination is None or source == destination:
            raise ValueError('Choose two different accounts')
        amount = positive_amount(data.get('amount'))
        transfer_date = date.fromisoformat(data.get('date', ''))
    except (TypeError, ValueError) as error:
        return jsonify(error=str(error)), 400
    try:
        # AUDIT-R1: lock the user row (standard order), apply, then prove
        # the source account's reservations still fit its balance.
        from entry_changes import record_change, snapshot as _snap
        before_snap = _snap(item, 'transfer') if item is not None else None
        if item is None:
            item = AccountTransfer(user_id=user_id)
        item.from_account_id, item.to_account_id = source, destination
        item.amount, item.date = amount, transfer_date
        db.session.add(item)
        db.session.flush()
        # Phase 2.7 completion: audit (undoable).
        record_change(user_id, 'transfer', item.id,
                      'create' if transfer_id is None else 'update',
                      before_snap, _snap(item, 'transfer'))
        assert_pocket_capacity(user_id, source, transfer_date)
        if before_snap:
            assert_pocket_capacity(user_id, before_snap['toAccountId'], date.fromisoformat(before_snap['date']))
        db.session.commit()
    except PocketCapacityError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 409
    return jsonify(id=item.id), 200 if transfer_id is not None else 201


@accounts_bp.delete('/account-transfers/<int:transfer_id>')
@jwt_required()
def delete_transfer(transfer_id):
    user_id = get_jwt_identity()
    try:
        User.query.filter_by(id=user_id).with_for_update().first()
        from entry_changes import record_change, snapshot as _snap_del
        item = AccountTransfer.query.filter_by(id=transfer_id, user_id=user_id).first_or_404()
        before_snap = _snap_del(item, 'transfer')
        destination, transfer_date = item.to_account_id, item.date
        db.session.delete(item)
        db.session.flush()
        record_change(user_id, 'transfer', transfer_id, 'delete', before_snap, None)
        # Removing an inbound transfer can underfund the destination:
        # capacity is proved on the (former) destination at its date.
        assert_pocket_capacity(user_id, destination, transfer_date)
        db.session.commit()
    except PocketCapacityError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 409
    return jsonify(message='Transfer deleted')


def _check_pocket_capacity(user_id, account_id, amount, exclude_pocket_id=None):
    """Checkpoint 2.4 guard: total reserved on an account must not exceed
    its live balance. Caller holds the user-row lock."""
    balance = _account_balances(user_id, date.today()).get(account_id)
    if balance is None:
        raise ValueError('Choose an account you own')
    query = SavingsPocket.query.filter_by(user_id=user_id, account_id=account_id)
    if exclude_pocket_id is not None:
        query = query.filter(SavingsPocket.id != exclude_pocket_id)
    others = query.with_entities(db.func.sum(SavingsPocket.reserved_amount)).scalar() or ZERO_MONEY
    if others + amount > balance:
        raise PocketCapacityError('Reserved amount exceeds the account balance')


def _reserved_for(user_id, account_id):
    if account_id is None:
        return ZERO_MONEY
    total = db.session.query(db.func.sum(SavingsPocket.reserved_amount)).filter_by(
        user_id=user_id, account_id=account_id).scalar()
    return total or ZERO_MONEY


def assert_pocket_capacity(user_id, account_id, as_of=None, reserved_override=None):
    """AUDIT-R1 guard: after the caller's pending mutation is FLUSHED,
    total reserved on the account must not exceed BOTH the projected
    balance as of `as_of` AND today's live balance. The entry-date
    projection covers future-dated entries (a later-dated outflow
    counts against capacity at its own date); the live check covers
    backdated entries whose window has already passed (user gate:
    undoing a Jan-3 lowering on Jan-6 must not strand a pocket that
    the live balance can no longer cover). Raises
    PocketCapacityError; caller rolls back and returns 409.
    Caller must hold the user-row lock."""
    if account_id is None:
        return
    reserved = _reserved_for(user_id, account_id) if reserved_override is None else reserved_override
    if reserved <= 0:
        return
    projected_date = as_of or date.today()
    balances = _account_balances(user_id, projected_date)
    if reserved > balances.get(account_id, ZERO_MONEY):
        raise PocketCapacityError(
            'This would spend money reserved in savings pockets. '
            'Reduce the pocket reservation first.')
    if projected_date != date.today():
        live = _account_balances(user_id, date.today()).get(account_id, ZERO_MONEY)
        if reserved > live:
            raise PocketCapacityError(
                'This would spend money reserved in savings pockets. '
                'Reduce the pocket reservation first.')


@accounts_bp.get('/savings-pockets')
@jwt_required()
def list_pockets():
    user_id = get_jwt_identity()
    pockets = SavingsPocket.query.filter_by(user_id=user_id).order_by(
        SavingsPocket.account_id, SavingsPocket.name).all()
    return jsonify(pockets=[_pocket_view(p) for p in pockets])


@accounts_bp.post('/savings-pockets', defaults={'pocket_id': None})
@accounts_bp.put('/savings-pockets/<int:pocket_id>')
@jwt_required()
def save_pocket(pocket_id):
    User.query.filter_by(id=get_jwt_identity()).with_for_update().first()
    user_id = get_jwt_identity()
    pocket = None
    if pocket_id is not None:
        pocket = SavingsPocket.query.filter_by(id=pocket_id, user_id=user_id).first_or_404()
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error='Expected a pocket object'), 400
    # Partial updates default to the existing row (PUT used by the
    # Accounts page always sends full objects; API callers may send
    # only the changed fields).
    name = data.get('name', pocket.name if pocket else None)
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
        return jsonify(error='Enter a pocket name'), 400
    name = name.strip()
    try:
        account_id = owned_account_id(user_id, data.get('accountId', pocket.account_id if pocket else None))
        if account_id is None:
            raise ValueError('Choose an account for this pocket')
        amount = nonnegative_amount(data.get('reservedAmount', pocket.reserved_amount if pocket else 0))
        _check_pocket_capacity(user_id, account_id, amount,
                               exclude_pocket_id=pocket.id if pocket else None)
        duplicate = SavingsPocket.query.filter_by(
            user_id=user_id, account_id=account_id, name=name)
        if pocket is not None:
            duplicate = duplicate.filter(SavingsPocket.id != pocket.id)
        if duplicate.first():
            return jsonify(error='A pocket with this name already exists on this account.'), 409
        if pocket is None:
            pocket = SavingsPocket(user_id=user_id)
        pocket.account_id, pocket.name, pocket.reserved_amount = account_id, name, amount
        db.session.add(pocket)
        db.session.commit()
    except PocketCapacityError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 409
    except ValueError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 400
    except Exception:
        db.session.rollback()
        return jsonify(error='Could not save the pocket'), 500
    return jsonify(_pocket_view(pocket)), 200 if pocket_id is not None else 201


@accounts_bp.delete('/savings-pockets/<int:pocket_id>')
@jwt_required()
def delete_pocket(pocket_id):
    User.query.filter_by(id=get_jwt_identity()).with_for_update().first()
    item = SavingsPocket.query.filter_by(id=pocket_id, user_id=get_jwt_identity()).first_or_404()
    db.session.delete(item)
    db.session.commit()
    return jsonify(message='Pocket deleted')


# --- Checkpoint 2.5: credit cards -------------------------------------
# Charges are card-linked Transactions (expenses with liability);
# payments are CreditCardPayment rows funded from an account and are
# never counted as expenses anywhere. Outstanding = signed charges
# (refunds net) - payments, derived live so it cannot drift.

def _signed_charge_amount():
    from sqlalchemy import case
    return case((Transaction.refund_of.isnot(None), -Transaction.amount),
                else_=Transaction.amount)


def _card_totals(user_id, card, as_of=None):
    if as_of and as_of < date.max:
        return _card_window_totals(user_id, card, date.min, as_of + timedelta(days=1))
    charges = db.session.query(db.func.sum(_signed_charge_amount())).filter(
        Transaction.user_id == user_id, Transaction.card_id == card.id
    ).scalar() or ZERO_MONEY
    payments = db.session.query(db.func.sum(CreditCardPayment.amount)).filter(
        CreditCardPayment.user_id == user_id, CreditCardPayment.card_id == card.id
    ).scalar() or ZERO_MONEY
    return charges, payments


def _month_day(year, month, day):
    return date(year, month, min(day, monthrange(year, month)[1]))


def _due_date(card, close):
    due = _month_day(close.year, close.month, card.due_day)
    if due <= close:
        due = _month_day(close.year + (close.month == 12), close.month % 12 + 1, card.due_day)
    return due


def _card_view(user_id, card, today=None):
    today = today or date.today()
    prev, close = _statement_cycle(card, today.year, today.month)
    close = prev if close > today else close
    due = _due_date(card, close)
    since = close + timedelta(days=1)
    end = today + timedelta(days=1)
    billed, settled = _card_window_totals(user_id, card, date.min, since)
    charges, payments = _card_window_totals(user_id, card, since, end)
    credits = db.session.query(db.func.sum(Transaction.amount)).filter(
        Transaction.user_id == user_id, Transaction.card_id == card.id,
        Transaction.date >= since, Transaction.date < end, Transaction.refund_of.isnot(None)
    ).scalar() or ZERO_MONEY
    closing = billed - settled
    outstanding = closing + charges - payments
    remaining = max(ZERO_MONEY, closing - payments - credits)
    minimum = (closing * card.min_due_percent / 100).quantize(Decimal('0.01'))
    status = ('No bill' if closing <= 0 else 'Paid' if not remaining else
              'Overdue' if today > due else 'Partially paid' if remaining < closing else 'Due')
    return dict(id=card.id, name=card.name, creditLimit=card.credit_limit, payLater=card.pay_later,
                billedAmount=closing, billedDate=close.isoformat(), dueDate=due.isoformat(),
                totalDue=remaining, minimumDue=max(ZERO_MONEY, minimum - payments - credits),
                unbilledAmount=outstanding - remaining, status=status,
                statementDay=card.statement_day, dueDay=card.due_day,
                minDuePercent=str(card.min_due_percent), totalCharges=billed + charges,
                totalPayments=settled + payments, outstanding=outstanding,
                availableCredit=card.credit_limit - outstanding)


def assert_card_capacity(user_id, card_id, when=None):
    if card_id is None:
        return
    card = CreditCard.query.filter_by(user_id=user_id, id=card_id).first()
    if not card:
        raise PocketCapacityError('The original card no longer exists.')
    for point in {when, date.today(), None}:
        charges, paid = _card_totals(user_id, card, point)
        if charges - paid > card.credit_limit:
            raise PocketCapacityError('This change would exceed the credit limit.')


def _receipt(user_id, data):
    """Called under the user lock. Bind each receipt to the operation and payload."""
    from hashlib import sha256
    import json
    from routes import _idempotency_key_from
    from models import IdempotencyKey
    key = _idempotency_key_from(data)
    if not key:
        return None, None, None
    fingerprint = sha256((request.path + json.dumps(data, sort_keys=True)).encode()).hexdigest()
    prior = IdempotencyKey.query.filter_by(user_id=user_id, key=key).first()
    if prior and prior.endpoint != fingerprint:
        raise ValueError('This request key already belongs to a different payment.')
    return key, fingerprint, prior


def _card_window_totals(user_id, card, start, end):
    """Signed charges and payments in [start, end) for a card."""
    charges = db.session.query(db.func.sum(_signed_charge_amount())).filter(
        Transaction.user_id == user_id, Transaction.card_id == card.id,
        Transaction.date >= start, Transaction.date < end).scalar() or ZERO_MONEY
    payments = db.session.query(db.func.sum(CreditCardPayment.amount)).filter(
        CreditCardPayment.user_id == user_id, CreditCardPayment.card_id == card.id,
        CreditCardPayment.date >= start, CreditCardPayment.date < end).scalar() or ZERO_MONEY
    return charges, payments


def _statement_cycle(card, year, month):
    """Cycle containing (year, month): (prev statement day, this statement day]."""
    end_day = _month_day(year, month, card.statement_day)
    prev_year, prev_month = (year - 1, 12) if month == 1 else (year, month - 1)
    start_day = _month_day(prev_year, prev_month, card.statement_day)
    return start_day, end_day


def _emi_view(plan, user_id):
    paid = db.session.query(db.func.sum(CreditCardPayment.amount)).filter(
        CreditCardPayment.user_id == user_id,
        CreditCardPayment.emi_plan_id == plan.id).scalar() or ZERO_MONEY
    from decimal import Decimal as _Decimal
    total_due = (plan.installment_amount * _Decimal(plan.tenure_months)).quantize(_Decimal('0.01'))
    if not plan.annual_rate:
        total_due = plan.principal_amount
    completed = int(paid // plan.installment_amount) if plan.installment_amount else 0
    month = plan.start_date.month - 1 + min(completed, plan.tenure_months - 1)
    due = _month_day(plan.start_date.year + month // 12, month % 12 + 1, plan.start_date.day)
    return dict(nextDue=due.isoformat() if paid < total_due else None, id=plan.id, cardId=plan.card_id, transactionId=plan.transaction_id,
                principalAmount=plan.principal_amount, annualRate=str(plan.annual_rate),
                tenureMonths=plan.tenure_months, installmentAmount=plan.installment_amount,
                totalDue=total_due, paidAmount=paid,
                remainingAmount=total_due - paid,
                startDate=plan.start_date.isoformat())


def _owned_card(user_id, card_id):
    if type(card_id) is not int:
        return None
    return CreditCard.query.filter_by(id=card_id, user_id=user_id).first()


@accounts_bp.get('/credit-cards')
@jwt_required()
def list_cards():
    user_id = get_jwt_identity()
    cards = CreditCard.query.filter_by(user_id=user_id).order_by(CreditCard.name).all()
    return jsonify(cards=[_card_view(user_id, card) for card in cards])


@accounts_bp.post('/credit-cards', defaults={'card_id': None})
@accounts_bp.put('/credit-cards/<int:card_id>')
@jwt_required()
def save_card(card_id):
    user_id = get_jwt_identity()
    User.query.filter_by(id=user_id).with_for_update().first()
    card = None
    if card_id is not None:
        card = CreditCard.query.filter_by(id=card_id, user_id=user_id).first_or_404()
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error='Expected a card object'), 400
    name = data.get('name')
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
        return jsonify(error='Enter a card name'), 400
    name = name.strip()
    try:
        limit = positive_amount(data.get('creditLimit', card.credit_limit if card else None))
        statement_day = data.get('statementDay', card.statement_day if card else None)
        due_day = data.get('dueDay', card.due_day if card else None)
        if type(statement_day) is not int or not 1 <= statement_day <= 31:
            raise ValueError('Statement day must be between 1 and 31')
        if type(due_day) is not int or not 1 <= due_day <= 31:
            raise ValueError('Due day must be between 1 and 31')
        # Phase 2.5 completion: minimum-due percent (0..100, default 5).
        from decimal import Decimal as _Dec, InvalidOperation as _Inv
        percent_raw = data.get('minDuePercent', card.min_due_percent if card else 5)
        try:
            min_due_percent = _Dec(str(percent_raw))
        except _Inv:
            raise ValueError('Enter a valid minimum-due percentage')
        if (not min_due_percent.is_finite() or min_due_percent < 0 or min_due_percent > 100
                or min_due_percent != min_due_percent.quantize(Decimal('0.001'))):
            raise ValueError('Minimum-due percentage must be between 0 and 100 with at most three decimal places')
        duplicate = CreditCard.query.filter_by(user_id=user_id, name=name)
        if card is not None:
            duplicate = duplicate.filter(CreditCard.id != card.id)
        if duplicate.first():
            return jsonify(error='A card with this name already exists.'), 409
        if card is None:
            card = CreditCard(user_id=user_id)
        pay_later = data.get('payLater', card.pay_later if card_id else False)
        if type(pay_later) is not bool:
            raise ValueError('Invalid Pay Later option')
        if card_id:
            charged, paid = _card_totals(user_id, card)
            if limit < charged - paid:
                raise ValueError('Credit limit is below current outstanding')
        card.pay_later = pay_later
        card.name, card.credit_limit = name, limit
        card.statement_day, card.due_day = statement_day, due_day
        if card_id:
            assert_card_capacity(user_id, card.id)
        card.min_due_percent = min_due_percent
        db.session.add(card)
        db.session.commit()
    except ValueError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 400
    return jsonify(_card_view(user_id, card)), 200 if card_id is not None else 201


@accounts_bp.delete('/credit-cards/<int:card_id>')
@jwt_required()
def delete_card(card_id):
    user_id = get_jwt_identity()
    User.query.filter_by(id=user_id).with_for_update().first()
    card = CreditCard.query.filter_by(id=card_id, user_id=user_id).first_or_404()
    charges, payments = _card_totals(user_id, card)
    from models import PlannedExpense
    if PlannedExpense.query.filter_by(user_id=user_id, card_id=card.id).first():
        return jsonify(error='This card has linked payment plans.'), 409
    # Refuse while money is owed or history attaches; settling to zero
    # and removing charges/payments first is an explicit user action.
    if charges - payments != ZERO_MONEY or CreditCardPayment.query.filter_by(
            user_id=user_id, card_id=card.id).first() or Transaction.query.filter_by(
            user_id=user_id, card_id=card.id).first():
        return jsonify(error='Settle this card and remove its charges/payments before deleting it.'), 409
    db.session.delete(card)
    db.session.commit()
    return jsonify(message='Card deleted')


@accounts_bp.post('/credit-cards/<int:card_id>/charges')
@jwt_required()
def charge_card(card_id):
    """Record a purchase on the card: an expense with liability, paid
    from no account. Category/payment method mirror expense entry."""
    user_id = get_jwt_identity()
    User.query.filter_by(id=user_id).with_for_update().first()
    card = CreditCard.query.filter_by(id=card_id, user_id=user_id).first_or_404()
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error='Expected a charge object'), 400
    category = data.get('category')
    if not isinstance(category, str) or not category.strip():
        return jsonify(error='Enter a category'), 400
    try:
        from routes import _record_idempotency
        key, fingerprint, prior = _receipt(user_id, data)
        if prior:
            return jsonify(id=prior.entry_id, idempotentReplay=True), 200
        amount = positive_amount(data.get('amount'))
        charge_date = date.fromisoformat(data.get('date', ''))
        charges, payments = _card_totals(user_id, card)
        if charges - payments + amount > card.credit_limit:
            return jsonify(error='This charge exceeds the available credit limit.'), 400
        charge = Transaction(
            user_id=user_id, card_id=card.id, account_id=None,
            category=category.strip(), amount=amount, date=charge_date,
            payment_method='Pay Later' if card.pay_later else 'Credit Card',
            notes=data.get('notes', ''), other_source=data.get('otherSource', ''),
        )
        # Phase 2.2: subcategory + tags under the user lock already held.
        from taxonomy import parse_tag_names, resolve_subcategory, sync_entry_tags
        from models import TransactionTag
        sub_id, _name = resolve_subcategory(
            user_id, 'expense', charge.category,
            data.get('subcategoryId'), data.get('subcategory'))
        charge.subcategory_id = sub_id
        db.session.add(charge)
        db.session.flush()
        assert_card_capacity(user_id, card.id, charge_date)
        sync_entry_tags(user_id, Transaction, TransactionTag, charge.id,
                        parse_tag_names(data.get('tags')))
        from entry_changes import record_change, snapshot
        record_change(user_id, 'expense', charge.id, 'create', None, snapshot(charge, 'expense'))
        _record_idempotency(user_id, key, fingerprint, 'charge_card', charge.id)
        db.session.commit()
        return jsonify(id=charge.id, cardId=card.id, amount=charge.amount,
                       category=charge.category, subcategoryId=charge.subcategory_id,
                       date=charge.date.isoformat()), 201
    except (TypeError, ValueError) as error:
        db.session.rollback()
        return jsonify(error=str(error)), 400


def record_card_payment(user_id, card, account_id, amount, pay_date):
    """Caller owns the user lock and commits the whole operation."""
    if not owned_account_id(user_id, account_id):
        raise ValueError('Choose the account paying this card')
    charges, payments = _card_totals(user_id, card)
    dated_charges, dated_paid = _card_totals(user_id, card, pay_date)
    outstanding = min(charges - payments, dated_charges - dated_paid)
    if amount > outstanding:
        raise ValueError('Payment exceeds the outstanding balance')
    payment = CreditCardPayment(
        user_id=user_id, card_id=card.id, account_id=account_id,
        amount=amount, date=pay_date,
    )
    db.session.add(payment)
    db.session.flush()
    from entry_changes import record_change as _rc, snapshot as _snap1
    _rc(user_id, 'card_payment', payment.id, 'create', None, _snap1(payment, 'card_payment'))
    assert_pocket_capacity(user_id, account_id, pay_date)
    return payment


@accounts_bp.post('/credit-cards/<int:card_id>/payments')
@jwt_required()
def pay_card(card_id):
    """Settle (part of) the card balance from an owned account.

    The payment debits the funding account's balance derivation but is
    NOT an expense: it appears in no spending total. Overpaying beyond
    outstanding is rejected rather than silently creating credit."""
    user_id = get_jwt_identity()
    User.query.filter_by(id=user_id).with_for_update().first()
    card = CreditCard.query.filter_by(id=card_id, user_id=user_id).first_or_404()
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error='Expected a payment object'), 400
    try:
        from routes import _record_idempotency
        key, fingerprint, prior = _receipt(user_id, data)
        if prior:
            return jsonify(id=prior.entry_id, idempotentReplay=True), 200
        account_id = owned_account_id(user_id, data.get('accountId'))
        amount = positive_amount(data.get('amount'))
        pay_date = date.fromisoformat(data.get('date', ''))
        payment = record_card_payment(user_id, card, account_id, amount, pay_date)
        _record_idempotency(user_id, key, fingerprint, 'pay_card', payment.id)
        db.session.commit()
        return jsonify(id=payment.id, cardId=card.id, accountId=account_id,
                       amount=payment.amount, date=payment.date.isoformat()), 201
    except PocketCapacityError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 409
    except (TypeError, ValueError) as error:
        db.session.rollback()
        return jsonify(error=str(error)), 400


@accounts_bp.get('/credit-cards/<int:card_id>/statement')
@jwt_required()
def card_statement(card_id):
    """Phase 2.5 completion (user decision 2026-12-12): derived cycle view.

    Cycle = (previous statement day, this statement day]. Opening
    outstanding = signed charges/payments before the cycle; charges and
    payments inside the cycle; closing = opening + charges - payments.
    Minimum due = min_due_percent of closing (to the cent). Due date =
    first clamped due day after the close. Read-only derivation —
    no stored statement rows."""
    user_id = get_jwt_identity()
    card = CreditCard.query.filter_by(id=card_id, user_id=user_id).first_or_404()
    try:
        if not {'month', 'year'}.intersection(request.args):
            close = date.fromisoformat(_card_view(user_id, card)['billedDate'])
        else:
            close = date.today()
        month = int(request.args.get('month', close.month))
        year = int(request.args.get('year', close.year))
        if not 1 <= month <= 12 or not 1900 <= year <= 9998:
            raise ValueError
    except (TypeError, ValueError):
        return jsonify(error='Choose a valid month and year'), 400
    start_day, end_day = _statement_cycle(card, year, month)
    from datetime import timedelta as _td
    cycle_start = start_day + _td(days=1)
    cycle_end_exclusive = end_day + _td(days=1)
    opening_charges, opening_payments = _card_window_totals(
        user_id, card, date.min, cycle_start)
    opening = opening_charges - opening_payments
    charges, payments = _card_window_totals(user_id, card, cycle_start, cycle_end_exclusive)
    closing = opening + charges - payments
    from decimal import Decimal as _Decimal
    percent = card.min_due_percent if card.min_due_percent is not None else _Decimal('5')
    minimum_due = (closing * percent / _Decimal('100')).quantize(_Decimal('0.01')) if closing > 0 else ZERO_MONEY
    due_date = _due_date(card, end_day)
    # EMI plan activity inside the cycle (informational).
    cycle_plans = EmiPlan.query.filter_by(user_id=user_id, card_id=card.id).all()
    return jsonify(
        cardId=card.id, cardName=card.name, statementDay=card.statement_day,
        dueDay=card.due_day, cycleStart=cycle_start.isoformat(),
        cycleEnd=end_day.isoformat(), dueDate=due_date.isoformat(),
        openingOutstanding=opening, chargesInCycle=charges,
        paymentsInCycle=payments, closingOutstanding=closing,
        minimumDue=minimum_due, minDuePercent=str(percent),
        creditLimit=card.credit_limit,
        availableCredit=card.credit_limit - closing,
        paymentHistory=[dict(id=p.id, date=p.date.isoformat(), accountId=p.account_id,
                             amount=p.amount, planId=p.emi_plan_id)
                        for p in CreditCardPayment.query.filter_by(user_id=user_id, card_id=card.id)
                        .order_by(CreditCardPayment.date.desc(), CreditCardPayment.id.desc())],
        unbilled=[dict(id=t.id, date=t.date.isoformat(), category=t.category,
                       amount=-t.amount if t.refund_of else t.amount)
                  for t in Transaction.query.filter_by(user_id=user_id, card_id=card.id)
                  .filter(Transaction.date > end_day, Transaction.date <= date.today())
                  .order_by(Transaction.date.desc(), Transaction.id.desc())],
        emiPlans=[_emi_view(p, user_id) for p in cycle_plans])


@accounts_bp.post('/credit-cards/<int:card_id>/charges/<int:transaction_id>/emi')
@jwt_required()
def convert_charge_to_emi(card_id, transaction_id):
    """Phase 2.5 completion: convert an existing charge into an EMI plan.

    The charge stays ONE expense (never double-counted). Installment =
    standard reducing-balance formula at the given annual rate (or
    principal/tenure at 0%), to the cent. One plan per charge."""
    user_id = get_jwt_identity()
    User.query.filter_by(id=user_id).with_for_update().first()
    card = CreditCard.query.filter_by(id=card_id, user_id=user_id).first_or_404()
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error='Expected an EMI object'), 400
    try:
        tenure = data.get('tenureMonths')
        if type(tenure) is not int or not 1 <= tenure <= 60:
            raise ValueError('Tenure must be a whole number of months between 1 and 60')
        from decimal import Decimal as _Dec, InvalidOperation as _Inv
        try:
            rate = _Dec(str(data.get('annualRate', 0)))
        except _Inv:
            raise ValueError('Enter a valid annual interest rate')
        if not rate.is_finite() or rate < 0 or rate > 100:
            raise ValueError('Annual rate must be between 0 and 100')
        start_raw = data.get('startDate', '')
        start_date = date.fromisoformat(start_raw) if isinstance(start_raw, str) and start_raw else date.today()
        charge = Transaction.query.filter_by(
            id=transaction_id, user_id=user_id, card_id=card.id).first()
        if charge is None or charge.refund_of is not None:
            return jsonify(error='Choose an owned, non-refund card charge'), 400
        if not start_raw:
            start_date = charge.date
        if EmiPlan.query.filter_by(transaction_id=charge.id).first():
            return jsonify(error='This charge is already converted to an EMI plan.'), 409
        principal = charge.amount
        if rate > 0:
            monthly_rate = rate / _Dec('1200')
            factor = (1 + monthly_rate) ** tenure
            installment = (principal * monthly_rate * factor / (factor - 1)).quantize(_Dec('0.01'))
        else:
            installment = (principal / _Dec(tenure)).quantize(_Dec('0.01'))
        if not installment or start_date < charge.date or start_date.year > 9994:
            raise ValueError('Choose a valid first installment date and an installment of at least one cent')
        plan = EmiPlan(user_id=user_id, card_id=card.id, transaction_id=charge.id,
                       principal_amount=principal, annual_rate=rate,
                       tenure_months=tenure, installment_amount=installment,
                       start_date=start_date)
        db.session.add(plan)
        db.session.commit()
    except (TypeError, ValueError) as error:
        db.session.rollback()
        return jsonify(error=str(error)), 400
    return jsonify(_emi_view(plan, user_id)), 201


@accounts_bp.post('/credit-cards/<int:card_id>/emi-plans/<int:plan_id>/payments')
@jwt_required()
def pay_emi_installment(card_id, plan_id):
    """Record one EMI installment settlement from an account. Like
    ordinary card payments: debits the funding account (pocket capacity
    proved), never an expense. Capped at the plan's remaining total."""
    user_id = get_jwt_identity()
    User.query.filter_by(id=user_id).with_for_update().first()
    card = CreditCard.query.filter_by(id=card_id, user_id=user_id).first_or_404()
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error='Expected a payment object'), 400
    try:
        from routes import _record_idempotency
        key, fingerprint, prior = _receipt(user_id, data)
        if prior:
            return jsonify(id=prior.entry_id, idempotentReplay=True), 200
        account_id = owned_account_id(user_id, data.get('accountId'))
        if account_id is None:
            raise ValueError('Choose the account paying this installment')
        amount = positive_amount(data.get('amount'))
        pay_date = date.fromisoformat(data.get('date', ''))
        plan = EmiPlan.query.filter_by(id=plan_id, user_id=user_id, card_id=card.id).first_or_404()
        view = _emi_view(plan, user_id)
        charges, paid = _card_totals(user_id, card)
        dated_charges, dated_paid = _card_totals(user_id, card, pay_date)
        if amount > min(charges - paid, dated_charges - dated_paid):
            raise ValueError('Payment exceeds outstanding. Record any billed interest separately.')
        if pay_date < plan.start_date:
            raise ValueError('Payment precedes the EMI start')
        if amount > view['remainingAmount']:
            raise ValueError('Payment exceeds the remaining EMI total')
        payment = CreditCardPayment(
            user_id=user_id, card_id=card.id, account_id=account_id,
            amount=amount, date=pay_date, emi_plan_id=plan.id)
        db.session.add(payment)
        db.session.flush()
        # Phase 2.7 completion: audit as emi_payment (undoable).
        from entry_changes import record_change as _rc2, snapshot as _snap2
        _rc2(user_id, 'emi_payment', payment.id, 'create', None, _snap2(payment, 'emi_payment'))
        assert_pocket_capacity(user_id, account_id, pay_date)
        _record_idempotency(user_id, key, fingerprint, 'pay_emi_installment', payment.id)
        db.session.commit()
    except PocketCapacityError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 409
    except (TypeError, ValueError) as error:
        db.session.rollback()
        return jsonify(error=str(error)), 400
    return jsonify(id=payment.id, planId=plan.id, amount=payment.amount,
                   date=payment.date.isoformat(),
                   remainingAmount=_emi_view(plan, user_id)['remainingAmount']), 201


@accounts_bp.post('/credit-cards/<int:card_id>/fees')
@jwt_required()
def post_card_fee(card_id):
    """Phase 2.5 completion: post an interest/fee charge to the card.

    A card-linked expense (category 'Interest' or 'Fee') that raises
    outstanding exactly once and counts in spending totals exactly
    once. Audited via entry_changes like every expense."""
    user_id = get_jwt_identity()
    User.query.filter_by(id=user_id).with_for_update().first()
    card = CreditCard.query.filter_by(id=card_id, user_id=user_id).first_or_404()
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error='Expected a fee object'), 400
    kind = data.get('kind', 'fee')
    if kind not in ('interest', 'fee'):
        return jsonify(error='Choose interest or fee'), 400
    try:
        from routes import _record_idempotency
        key, fingerprint, prior = _receipt(user_id, data)
        if prior:
            return jsonify(id=prior.entry_id, idempotentReplay=True), 200
        amount = positive_amount(data.get('amount'))
        fee_date = date.fromisoformat(data.get('date', ''))
        charges, payments = _card_totals(user_id, card)
        if charges - payments + amount > card.credit_limit:
            return jsonify(error='This fee exceeds the available credit limit.'), 400
        fee = Transaction(
            user_id=user_id, card_id=card.id, account_id=None,
            category='Interest' if kind == 'interest' else 'Fee',
            amount=amount, date=fee_date,
            payment_method='Pay Later' if card.pay_later else 'Credit Card',
            notes=data.get('notes', ''), other_source='')
        db.session.add(fee)
        db.session.flush()
        assert_card_capacity(user_id, card.id, fee_date)
        from entry_changes import record_change, snapshot
        record_change(user_id, 'expense', fee.id, 'create', None, snapshot(fee, 'expense'))
        _record_idempotency(user_id, key, fingerprint, 'post_card_fee', fee.id)
        db.session.commit()
    except (TypeError, ValueError) as error:
        db.session.rollback()
        return jsonify(error=str(error)), 400
    return jsonify(id=fee.id, cardId=card.id, kind=kind, category=fee.category,
                   amount=fee.amount, date=fee.date.isoformat()), 201


# --- Checkpoint 2.6: loans --------------------------------------------
# Outstanding principal = principal - repaid principal (interest is
# tracked separately and never added to principal). A repayment may
# omit the split: interest is then estimated from the stored annual
# rate on outstanding principal for the period since start/last
# repayment, rounded to the cent; any remainder is principal. Explicit
# splits always win. EMI fields (expected amount + next due) are
# planning metadata; no automatic debiting occurs.

def _loan_totals(user_id, loan, as_of=None):
    repaid_principal, repaid_interest = db.session.query(
        db.func.sum(LoanRepayment.principal_amount),
        db.func.sum(LoanRepayment.interest_amount),
    ).filter(LoanRepayment.user_id == user_id, LoanRepayment.loan_id == loan.id,
             LoanRepayment.date <= (as_of or date.max)).one()
    return repaid_principal or ZERO_MONEY, repaid_interest or ZERO_MONEY


def _accrued_estimate(user_id, loan, outstanding_principal):
    """Phase 2.5/2.6 completion (user decision 2026-12-12): read-only
    projection of interest accrued since start/last repayment at the
    stored rate (simple interest, to the cent) — the same window the
    auto-split uses. NEVER stored and NEVER in totals; it is an
    estimate for planning only. 0 when rate is 0 or nothing is owed."""
    if not loan.annual_rate or outstanding_principal <= 0:
        return ZERO_MONEY
    last = db.session.query(db.func.max(LoanRepayment.date)).filter(
        LoanRepayment.user_id == user_id, LoanRepayment.loan_id == loan.id).scalar() or loan.start_date
    days = max((date.today() - last).days, 0)
    from decimal import Decimal as _Decimal
    return (outstanding_principal * _Decimal(str(loan.annual_rate))
            * _Decimal(days) / _Decimal(36500)).quantize(_Decimal('0.01'))


def _loan_view(user_id, loan):
    repaid_principal, repaid_interest = _loan_totals(user_id, loan, date.today())
    outstanding = loan.principal_amount - repaid_principal if loan.start_date <= date.today() else ZERO_MONEY
    return dict(id=loan.id, name=loan.name, direction=loan.direction,
                principalAmount=loan.principal_amount, annualRate=str(loan.annual_rate),
                accountId=loan.account_id,
                startDate=loan.start_date.isoformat(),
                expectedEmi=loan.expected_emi,
                nextDue=loan.next_due.isoformat() if loan.next_due else None,
                repaidPrincipal=repaid_principal, repaidInterest=repaid_interest,
                outstandingPrincipal=outstanding,
                repayments=[dict(id=r.id, accountId=r.account_id, date=r.date.isoformat(),
                                 principal=r.principal_amount, interest=r.interest_amount,
                                 amount=r.principal_amount + r.interest_amount)
                            for r in LoanRepayment.query.filter_by(user_id=user_id, loan_id=loan.id)
                            .order_by(LoanRepayment.date.desc(), LoanRepayment.id.desc())],
                fees=[dict(id=t.id, date=t.date.isoformat(), amount=t.amount, accountId=t.account_id)
                      for t in Transaction.query.filter_by(user_id=user_id, loan_fee_id=loan.id)
                      .order_by(Transaction.date.desc())],
                # Phase 2.5/2.6 completion: cash-basis estimate only.
                accruedInterestEstimate=_accrued_estimate(user_id, loan, outstanding))


@accounts_bp.get('/loans')
@jwt_required()
def list_loans():
    user_id = get_jwt_identity()
    loans = Loan.query.filter_by(user_id=user_id).order_by(Loan.name).all()
    return jsonify(loans=[_loan_view(user_id, loan) for loan in loans])


@accounts_bp.post('/loans', defaults={'loan_id': None})
@accounts_bp.put('/loans/<int:loan_id>')
@jwt_required()
def save_loan(loan_id):
    user_id = get_jwt_identity()
    User.query.filter_by(id=user_id).with_for_update().first()
    loan = None
    if loan_id is not None:
        loan = Loan.query.filter_by(id=loan_id, user_id=user_id).first_or_404()
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error='Expected a loan object'), 400
    name = data.get('name', loan.name if loan else None)
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
        return jsonify(error='Enter a loan name'), 400
    name = name.strip()
    direction = data.get('direction', loan.direction if loan else None)
    if direction not in ('borrowed', 'lent'):
        return jsonify(error='Choose whether you borrowed or lent this money'), 400
    try:
        principal = positive_amount(data.get('principalAmount', loan.principal_amount if loan else None))
        rate_raw = data.get('annualRate', loan.annual_rate if loan else 0)
        from decimal import Decimal as _Decimal, InvalidOperation as _InvalidOperation
        try:
            rate = _Decimal(str(rate_raw))
        except _InvalidOperation:
            raise ValueError('Enter a valid annual interest rate')
        if not rate.is_finite() or rate < 0 or rate > 100:
            raise ValueError('Annual rate must be between 0 and 100')
        start_raw = data.get('startDate', loan.start_date.isoformat() if loan else None)
        if not isinstance(start_raw, str):
            raise ValueError('Enter a valid loan start date')
        start = date.fromisoformat(start_raw)
        account_id = owned_account_id(user_id, data.get('accountId', loan.account_id if loan else None))
        emi_raw = data.get('expectedEmi', loan.expected_emi if loan else None)
        emi = nonnegative_amount(emi_raw) if emi_raw not in (None, '') else None
        due_raw = data.get('nextDue', loan.next_due.isoformat() if loan and loan.next_due else None)
        next_due = date.fromisoformat(due_raw) if due_raw else None
        duplicate = Loan.query.filter_by(user_id=user_id, name=name)
        if loan is not None:
            duplicate = duplicate.filter(Loan.id != loan.id)
        if duplicate.first():
            return jsonify(error='A loan with this name already exists.'), 409
        old_account = loan.account_id if loan else None
        old_date = loan.start_date if loan else None
        if next_due and next_due < start:
            raise ValueError('Due date precedes the loan')
        if loan and (start != old_date or direction != loan.direction) and (
                LoanRepayment.query.filter_by(user_id=user_id, loan_id=loan.id).first() or
                Transaction.query.filter_by(user_id=user_id, loan_fee_id=loan.id).first()):
            raise ValueError('Cannot change start or direction after a repayment or fee')
        # Outstanding can never go negative after principal reduction.
        if loan is not None:
            repaid_principal, _ = _loan_totals(user_id, loan)
            if principal < repaid_principal:
                raise ValueError('Principal cannot be below the amount already repaid')
        if loan is None:
            loan = Loan(user_id=user_id)
        loan.name, loan.direction = name, direction
        loan.principal_amount, loan.annual_rate = principal, rate
        loan.account_id, loan.start_date = account_id, start
        loan.expected_emi, loan.next_due = emi, next_due
        db.session.add(loan)
        db.session.flush()
        # AUDIT-R1: editing principal/start date shifts derived balances;
        # neither the old nor the new account may drop below reserved.
        assert_pocket_capacity(user_id, account_id, start)
        if old_account:
            assert_pocket_capacity(user_id, old_account, old_date)
        db.session.commit()
    except PocketCapacityError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 409
    except ValueError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 400
    return jsonify(_loan_view(user_id, loan)), 200 if loan_id is not None else 201


@accounts_bp.delete('/loans/<int:loan_id>')
@jwt_required()
def delete_loan(loan_id):
    user_id = get_jwt_identity()
    User.query.filter_by(id=user_id).with_for_update().first()
    loan = Loan.query.filter_by(id=loan_id, user_id=user_id).first_or_404()
    repaid_principal, repaid_interest = _loan_totals(user_id, loan)
    if repaid_principal or repaid_interest or LoanRepayment.query.filter_by(
            user_id=user_id, loan_id=loan.id).first():
        return jsonify(error='Remove this loan’s repayments before deleting it.'), 409
    if Transaction.query.filter_by(user_id=user_id, loan_fee_id=loan.id).first():
        return jsonify(error='Remove linked fees before deleting this loan.'), 409
    db.session.delete(loan)
    db.session.flush()
    try:
        assert_pocket_capacity(user_id, loan.account_id, loan.start_date)
    except PocketCapacityError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 409
    db.session.commit()
    return jsonify(message='Loan deleted')


@accounts_bp.post('/loans/<int:loan_id>/repayments')
@jwt_required()
def repay_loan(loan_id):
    user_id = get_jwt_identity()
    User.query.filter_by(id=user_id).with_for_update().first()
    loan = Loan.query.filter_by(id=loan_id, user_id=user_id).first_or_404()
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error='Expected a repayment object'), 400
    try:
        from routes import _record_idempotency
        key, fingerprint, prior = _receipt(user_id, data)
        if prior:
            return jsonify(id=prior.entry_id, idempotentReplay=True), 200
        account_id = owned_account_id(user_id, data.get('accountId', loan.account_id))
        if account_id is None:
            raise ValueError('Choose the account this repayment moves through')
        total = positive_amount(data.get('amount'))
        pay_date = date.fromisoformat(data.get('date', ''))
        # AUDIT-R1 (user decision 2026-12-12): interest is attributed to
        # the repayment date (cash basis). Nothing may be repaid before
        # the loan starts, and an out-of-order (backdated) repayment
        # needs an explicit principal/interest split — the rate estimate
        # from the latest repayment would be meaningless for it.
        if pay_date < loan.start_date:
            raise ValueError('Repayment date cannot be before the loan start date')
        repaid_principal, _ = _loan_totals(user_id, loan)
        outstanding = loan.principal_amount - repaid_principal
        if 'principalAmount' in data or 'interestAmount' in data:
            principal_part = nonnegative_amount(data.get('principalAmount', 0))
            interest_part = nonnegative_amount(data.get('interestAmount', 0))
            if principal_part + interest_part != total:
                raise ValueError('Principal plus interest must equal the repayment amount')
        else:
            last = db.session.query(db.func.max(LoanRepayment.date)).filter(
                LoanRepayment.user_id == user_id, LoanRepayment.loan_id == loan.id
            ).scalar()
            if last is not None and pay_date < last:
                raise ValueError(
                    'This repayment is dated before an existing repayment; '
                    'give an explicit principal/interest split')
            if loan.annual_rate and outstanding > 0:
                # Auto-split: interest on outstanding since start/last
                # repayment at the stored rate (simple interest, to the cent).
                anchor = last or loan.start_date
                days = max((pay_date - anchor).days, 0)
                from decimal import Decimal as _Decimal
                interest_part = (outstanding * _Decimal(str(loan.annual_rate))
                                 * _Decimal(days) / _Decimal(36500)).quantize(_Decimal('0.01'))
                if interest_part > total:
                    interest_part = total
                principal_part = total - interest_part
            else:
                principal_part, interest_part = total, ZERO_MONEY
        if principal_part > outstanding:
            raise ValueError('Principal repaid exceeds the outstanding principal')
        repayment = LoanRepayment(
            user_id=user_id, loan_id=loan.id, account_id=account_id,
            principal_amount=principal_part, interest_amount=interest_part,
            date=pay_date,
        )
        db.session.add(repayment)
        db.session.flush()
        # Phase 2.7 completion: audit (undoable).
        from entry_changes import record_change as _rc3, snapshot as _snap3
        _rc3(user_id, 'loan_repayment', repayment.id, 'create', None, _snap3(repayment, 'loan_repayment'))
        assert_pocket_capacity(user_id, account_id, pay_date)
        _record_idempotency(user_id, key, fingerprint, 'repay_loan', repayment.id)
        db.session.commit()
        return jsonify(id=repayment.id, loanId=loan.id, accountId=account_id,
                       principalAmount=principal_part, interestAmount=interest_part,
                       amount=total, date=pay_date.isoformat()), 201
    except PocketCapacityError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 409
    except (TypeError, ValueError) as error:
        db.session.rollback()
        return jsonify(error=str(error)), 400


@accounts_bp.post('/loans/<int:loan_id>/fees')
@jwt_required()
def loan_fee(loan_id):
    user_id = get_jwt_identity()
    User.query.filter_by(id=user_id).with_for_update().first()
    loan = Loan.query.filter_by(id=loan_id, user_id=user_id, direction='borrowed').first_or_404()
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error='Expected fee details'), 400
    try:
        from routes import _record_idempotency
        key, fingerprint, prior = _receipt(user_id, data)
        if prior:
            return jsonify(id=prior.entry_id, idempotentReplay=True), 200
        account_id = owned_account_id(user_id, data.get('accountId'))
        when = date.fromisoformat(data.get('date', ''))
        if not account_id or when < loan.start_date:
            raise ValueError('Choose a funding account and date on or after the loan start')
        fee = Transaction(user_id=user_id, loan_fee_id=loan.id, account_id=account_id,
                          category='Loan fees', payment_method='Loan', notes=loan.name,
                          amount=positive_amount(data.get('amount')), date=when)
        db.session.add(fee)
        db.session.flush()
        from entry_changes import record_change, snapshot
        record_change(user_id, 'expense', fee.id, 'create', None, snapshot(fee, 'expense'))
        assert_pocket_capacity(user_id, account_id, when)
        _record_idempotency(user_id, key, fingerprint, 'loan_fee', fee.id)
        db.session.commit()
        return jsonify(id=fee.id), 201
    except PocketCapacityError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 409
    except (TypeError, ValueError) as error:
        db.session.rollback()
        return jsonify(error=str(error)), 400
