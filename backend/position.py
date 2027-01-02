"""Cash and debt movements over the same half-open period as the ledger."""
from datetime import date, timedelta

from accounts import _signed_charge_amount
from extensions import db
from models import Adjustment, Budget, CreditCardPayment, Loan, LoanRepayment, Transaction
from money import ZERO_MONEY


def movements(user_id, start, end, income, expenses):
    def total(model, column, when, *conditions):
        return db.session.query(db.func.sum(column)).filter(
            model.user_id == user_id, when >= start, when < end, *conditions).scalar() or ZERO_MONEY

    charges = total(Transaction, _signed_charge_amount(), Transaction.date, Transaction.card_id.isnot(None))
    payments = total(CreditCardPayment, CreditCardPayment.amount, CreditCardPayment.date)
    corrections = total(Adjustment, Adjustment.amount, Adjustment.date)

    def principal(direction):
        issued = total(Loan, Loan.principal_amount, Loan.start_date, Loan.direction == direction)
        returned = db.session.query(db.func.sum(LoanRepayment.principal_amount)).join(
            Loan, Loan.id == LoanRepayment.loan_id).filter(
                Loan.user_id == user_id, Loan.direction == direction, LoanRepayment.user_id == user_id,
                LoanRepayment.date >= start, LoanRepayment.date < end).scalar() or ZERO_MONEY
        return issued, returned

    borrowed, repaid = principal('borrowed')
    lent, collected = principal('lent')
    inflow = income + borrowed + collected
    outflow = expenses - charges + payments + repaid + lent
    return dict(inflow=inflow, outflow=outflow, net=inflow - outflow, adjustments=corrections,
                cardCharges=charges, cardPayments=payments, principalRepaid=repaid,
                borrowed=borrowed, lent=lent, principalReceived=collected,
                debtChange=charges - payments + borrowed - repaid)


def current_position(user_id):
    from intelligence import _obligations
    today = date.today()
    debt = movements(user_id, date.min, today + timedelta(days=1), ZERO_MONEY, ZERO_MONEY)['debtChange']
    return dict(debt=debt, bills=_obligations(user_id, today, today + timedelta(days=30)))


def budget_performance(user_id, start, end):
    from routes import _budget_view, _budget_window, _get_budget_spent
    rows = []
    for budget in Budget.query.filter_by(user_id=user_id).all():
        first, stop = _budget_window(budget)
        if first < end and stop > start:
            rows.append(dict(**_budget_view(budget), spent=_get_budget_spent(user_id, budget)))
    return rows
