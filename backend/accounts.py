from datetime import date

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from extensions import db
from models import (Account, AccountTransfer, CreditCard, CreditCardPayment,
                    Income, Loan, LoanRepayment, SavingsPocket, Transaction, User)
from money import ZERO_MONEY, finite_amount, nonnegative_amount, positive_amount

accounts_bp = Blueprint('accounts', __name__)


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
    balances = {}
    for item in Account.query.filter_by(user_id=user_id).order_by(Account.id):
        balances[item.id] = (item.opening_balance + income.get(item.id, 0) - expense.get(item.id, 0)
                             + incoming.get(item.id, 0) - outgoing.get(item.id, 0)
                             - card_payments.get(item.id, ZERO_MONEY)
                             + loan_principal.get(item.id, ZERO_MONEY)
                             + loan_flows.get(item.id, ZERO_MONEY))
    return balances


@accounts_bp.get('/accounts')
@jwt_required()
def list_accounts():
    user_id = get_jwt_identity()
    today = date.today()
    income = sums(Income, Income.account_id, user_id, today)
    expense = sums(Transaction, Transaction.account_id, user_id, today)
    incoming = sums(AccountTransfer, AccountTransfer.to_account_id, user_id, today)
    outgoing = sums(AccountTransfer, AccountTransfer.from_account_id, user_id, today)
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
    transfers = [{
        'id': item.id, 'fromAccountId': item.from_account_id, 'toAccountId': item.to_account_id,
        'amount': item.amount, 'date': item.date.isoformat(),
    } for item in AccountTransfer.query.filter_by(user_id=user_id)
        .order_by(AccountTransfer.date.desc(), AccountTransfer.id.desc()).limit(30)]
    pockets = [_pocket_view(p) for p in SavingsPocket.query.filter_by(user_id=user_id)
               .order_by(SavingsPocket.account_id, SavingsPocket.name).all()]
    total_reserved = sum((reserved_by_account.values()), ZERO_MONEY)
    return jsonify(
        accounts=accounts, transfers=transfers, pockets=pockets,
        # Available spendable funds exclude savings accounts AND pocket
        # reservations; fullBalance is unchanged (money never double-counted).
        availableBalance=sum((item['availableAccountBalance'] for item in accounts
                              if item['kind'] != 'savings'), ZERO_MONEY),
        reservedBalance=total_reserved,
        fullBalance=sum((item['balance'] for item in accounts), ZERO_MONEY),
        unassignedBalance=income.get(None, ZERO_MONEY) - expense.get(None, ZERO_MONEY),
    )


@accounts_bp.post('/accounts', defaults={'account_id': None})
@accounts_bp.put('/accounts/<int:account_id>')
@jwt_required()
def create_account(account_id):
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
        amount = finite_amount(data.get('openingBalance', 0))
    except ValueError as error:
        return jsonify(error=str(error)), 400
    if item is None:
        item = Account(user_id=get_jwt_identity())
    item.name, item.kind, item.opening_balance = name.strip(), kind, amount
    db.session.add(item)
    db.session.commit()
    return jsonify(id=item.id), 200 if account_id is not None else 201


@accounts_bp.post('/account-transfers', defaults={'transfer_id': None})
@accounts_bp.put('/account-transfers/<int:transfer_id>')
@jwt_required()
def create_transfer(transfer_id):
    item = None
    if transfer_id is not None:
        item = AccountTransfer.query.filter_by(id=transfer_id, user_id=get_jwt_identity()).first_or_404()
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error='Expected a transfer object'), 400
    user_id = get_jwt_identity()
    try:
        source = owned_account_id(user_id, data.get('fromAccountId'))
        destination = owned_account_id(user_id, data.get('toAccountId'))
        if source is None or destination is None or source == destination:
            raise ValueError('Choose two different accounts')
        amount = positive_amount(data.get('amount'))
        transfer_date = date.fromisoformat(data.get('date', ''))
    except (TypeError, ValueError) as error:
        return jsonify(error=str(error)), 400
    if item is None:
        item = AccountTransfer(user_id=user_id)
    item.from_account_id, item.to_account_id = source, destination
    item.amount, item.date = amount, transfer_date
    db.session.add(item)
    db.session.commit()
    return jsonify(id=item.id), 200 if transfer_id is not None else 201


@accounts_bp.delete('/account-transfers/<int:transfer_id>')
@jwt_required()
def delete_transfer(transfer_id):
    item = AccountTransfer.query.filter_by(id=transfer_id, user_id=get_jwt_identity()).first_or_404()
    db.session.delete(item)
    db.session.commit()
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
        raise ValueError('Reserved amount exceeds the account balance')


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
        User.query.filter_by(id=user_id).with_for_update().first()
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


def _card_totals(user_id, card):
    charges = db.session.query(db.func.sum(_signed_charge_amount())).filter(
        Transaction.user_id == user_id, Transaction.card_id == card.id
    ).scalar() or ZERO_MONEY
    payments = db.session.query(db.func.sum(CreditCardPayment.amount)).filter(
        CreditCardPayment.user_id == user_id, CreditCardPayment.card_id == card.id
    ).scalar() or ZERO_MONEY
    return charges, payments


def _card_view(user_id, card):
    charges, payments = _card_totals(user_id, card)
    outstanding = charges - payments
    return dict(id=card.id, name=card.name, creditLimit=card.credit_limit,
                statementDay=card.statement_day, dueDay=card.due_day,
                totalCharges=charges, totalPayments=payments,
                outstanding=outstanding,
                availableCredit=card.credit_limit - outstanding)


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
        if type(statement_day) is not int or not 1 <= statement_day <= 28:
            raise ValueError('Statement day must be between 1 and 28')
        if type(due_day) is not int or not 1 <= due_day <= 31:
            raise ValueError('Due day must be between 1 and 31')
        User.query.filter_by(id=user_id).with_for_update().first()
        duplicate = CreditCard.query.filter_by(user_id=user_id, name=name)
        if card is not None:
            duplicate = duplicate.filter(CreditCard.id != card.id)
        if duplicate.first():
            return jsonify(error='A card with this name already exists.'), 409
        if card is None:
            card = CreditCard(user_id=user_id)
        card.name, card.credit_limit = name, limit
        card.statement_day, card.due_day = statement_day, due_day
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
    card = CreditCard.query.filter_by(id=card_id, user_id=user_id).first_or_404()
    charges, payments = _card_totals(user_id, card)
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
    card = CreditCard.query.filter_by(id=card_id, user_id=user_id).first_or_404()
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error='Expected a charge object'), 400
    category = data.get('category')
    if not isinstance(category, str) or not category.strip():
        return jsonify(error='Enter a category'), 400
    try:
        amount = positive_amount(data.get('amount'))
        charge_date = date.fromisoformat(data.get('date', ''))
        User.query.filter_by(id=user_id).with_for_update().first()
        charges, payments = _card_totals(user_id, card)
        if charges - payments + amount > card.credit_limit:
            return jsonify(error='This charge exceeds the available credit limit.'), 400
        charge = Transaction(
            user_id=user_id, card_id=card.id, account_id=None,
            category=category.strip(), amount=amount, date=charge_date,
            payment_method=data.get('paymentMethod', 'Credit Card'),
            notes=data.get('notes', ''), other_source=data.get('otherSource', ''),
        )
        db.session.add(charge)
        db.session.flush()
        from entry_changes import record_change, snapshot
        record_change(user_id, 'expense', charge.id, 'create', None, snapshot(charge, 'expense'))
        db.session.commit()
        return jsonify(id=charge.id, cardId=card.id, amount=charge.amount,
                       category=charge.category, date=charge.date.isoformat()), 201
    except (TypeError, ValueError) as error:
        db.session.rollback()
        return jsonify(error=str(error)), 400


@accounts_bp.post('/credit-cards/<int:card_id>/payments')
@jwt_required()
def pay_card(card_id):
    """Settle (part of) the card balance from an owned account.

    The payment debits the funding account's balance derivation but is
    NOT an expense: it appears in no spending total. Overpaying beyond
    outstanding is rejected rather than silently creating credit."""
    user_id = get_jwt_identity()
    card = CreditCard.query.filter_by(id=card_id, user_id=user_id).first_or_404()
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error='Expected a payment object'), 400
    try:
        account_id = owned_account_id(user_id, data.get('accountId'))
        if account_id is None:
            raise ValueError('Choose the account paying this card')
        amount = positive_amount(data.get('amount'))
        pay_date = date.fromisoformat(data.get('date', ''))
        User.query.filter_by(id=user_id).with_for_update().first()
        charges, payments = _card_totals(user_id, card)
        outstanding = charges - payments
        if amount > outstanding:
            raise ValueError('Payment exceeds the outstanding balance')
        payment = CreditCardPayment(
            user_id=user_id, card_id=card.id, account_id=account_id,
            amount=amount, date=pay_date,
        )
        db.session.add(payment)
        db.session.commit()
        return jsonify(id=payment.id, cardId=card.id, accountId=account_id,
                       amount=payment.amount, date=payment.date.isoformat()), 201
    except (TypeError, ValueError) as error:
        db.session.rollback()
        return jsonify(error=str(error)), 400


# --- Checkpoint 2.6: loans --------------------------------------------
# Outstanding principal = principal - repaid principal (interest is
# tracked separately and never added to principal). A repayment may
# omit the split: interest is then estimated from the stored annual
# rate on outstanding principal for the period since start/last
# repayment, rounded to the cent; any remainder is principal. Explicit
# splits always win. EMI fields (expected amount + next due) are
# planning metadata; no automatic debiting occurs.

def _loan_totals(user_id, loan):
    repaid_principal, repaid_interest = db.session.query(
        db.func.sum(LoanRepayment.principal_amount),
        db.func.sum(LoanRepayment.interest_amount),
    ).filter(LoanRepayment.user_id == user_id, LoanRepayment.loan_id == loan.id).one()
    return repaid_principal or ZERO_MONEY, repaid_interest or ZERO_MONEY


def _loan_view(user_id, loan):
    repaid_principal, repaid_interest = _loan_totals(user_id, loan)
    return dict(id=loan.id, name=loan.name, direction=loan.direction,
                principalAmount=loan.principal_amount, annualRate=str(loan.annual_rate),
                accountId=loan.account_id,
                startDate=loan.start_date.isoformat(),
                expectedEmi=loan.expected_emi,
                nextDue=loan.next_due.isoformat() if loan.next_due else None,
                repaidPrincipal=repaid_principal, repaidInterest=repaid_interest,
                outstandingPrincipal=loan.principal_amount - repaid_principal)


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
        User.query.filter_by(id=user_id).with_for_update().first()
        duplicate = Loan.query.filter_by(user_id=user_id, name=name)
        if loan is not None:
            duplicate = duplicate.filter(Loan.id != loan.id)
        if duplicate.first():
            return jsonify(error='A loan with this name already exists.'), 409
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
        db.session.commit()
    except ValueError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 400
    return jsonify(_loan_view(user_id, loan)), 200 if loan_id is not None else 201


@accounts_bp.delete('/loans/<int:loan_id>')
@jwt_required()
def delete_loan(loan_id):
    user_id = get_jwt_identity()
    loan = Loan.query.filter_by(id=loan_id, user_id=user_id).first_or_404()
    repaid_principal, repaid_interest = _loan_totals(user_id, loan)
    if repaid_principal or repaid_interest or LoanRepayment.query.filter_by(
            user_id=user_id, loan_id=loan.id).first():
        return jsonify(error='Remove this loan’s repayments before deleting it.'), 409
    db.session.delete(loan)
    db.session.commit()
    return jsonify(message='Loan deleted')


@accounts_bp.post('/loans/<int:loan_id>/repayments')
@jwt_required()
def repay_loan(loan_id):
    user_id = get_jwt_identity()
    loan = Loan.query.filter_by(id=loan_id, user_id=user_id).first_or_404()
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error='Expected a repayment object'), 400
    try:
        account_id = owned_account_id(user_id, data.get('accountId', loan.account_id))
        if account_id is None:
            raise ValueError('Choose the account this repayment moves through')
        total = positive_amount(data.get('amount'))
        pay_date = date.fromisoformat(data.get('date', ''))
        User.query.filter_by(id=user_id).with_for_update().first()
        repaid_principal, _ = _loan_totals(user_id, loan)
        outstanding = loan.principal_amount - repaid_principal
        if 'principalAmount' in data or 'interestAmount' in data:
            principal_part = nonnegative_amount(data.get('principalAmount', 0))
            interest_part = nonnegative_amount(data.get('interestAmount', 0))
            if principal_part + interest_part != total:
                raise ValueError('Principal plus interest must equal the repayment amount')
        elif loan.annual_rate and outstanding > 0:
            # Auto-split: interest on outstanding since start/last
            # repayment at the stored rate (simple interest, to the cent).
            last = db.session.query(db.func.max(LoanRepayment.date)).filter(
                LoanRepayment.user_id == user_id, LoanRepayment.loan_id == loan.id
            ).scalar() or loan.start_date
            days = max((pay_date - last).days, 0)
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
        db.session.commit()
        return jsonify(id=repayment.id, loanId=loan.id, accountId=account_id,
                       principalAmount=principal_part, interestAmount=interest_part,
                       amount=total, date=pay_date.isoformat()), 201
    except (TypeError, ValueError) as error:
        db.session.rollback()
        return jsonify(error=str(error)), 400
