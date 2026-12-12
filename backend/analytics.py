"""Checkpoint 4.1: period-aware financial analytics aggregates.

GET /analytics?preset=daily|weekly|monthly|quarterly|yearly|salary|custom
  &month=&year=&start=&end=&includeSavings=0|1

Actual recorded data only — no forecasts. Expense sums always use the
signed refund-aware expression from routes.expense_amount(); income,
transfers, loan principal, card settlements and pocket reservations
never enter income/expense totals (Module 01 safeguards). Savings
visibility follows the module rule: savings-account/goal figures are
returned as null unless includeSavings=1 explicitly requests them.

Period completeness is explicit: `complete` is False while the period
contains today (in-progress) or starts after today (future); closed
past periods report True.
"""
from datetime import date, datetime, timedelta
from decimal import Decimal

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from accounts import _account_balances, _card_totals, _loan_totals
from extensions import db
from models import (Account, CreditCard, Income, Loan, SavingsPocket,
                    SavingGoal, Schedule, Transaction)
from money import ZERO_MONEY
from routes import ESSENTIAL_CATEGORIES, expense_amount

analytics_bp = Blueprint('analytics', __name__)
PRESETS = ('daily', 'weekly', 'monthly', 'quarterly', 'yearly', 'salary', 'custom')


def _month_window(year, month):
    start = date(year, month, 1)
    end = date(year + (month == 12), month % 12 + 1, 1)
    return start, end


def _resolve_period():
    """Return (preset, start_inclusive, end_exclusive, meta) or (None, error)."""
    today = datetime.now().date()
    preset = request.args.get('preset', 'monthly')
    if preset not in PRESETS:
        raise ValueError('Choose a valid analytics period')
    try:
        month = int(request.args.get('month', today.month))
        year = int(request.args.get('year', today.year))
        anchor = request.args.get('date', today.isoformat())
        anchor_date = date.fromisoformat(anchor)
    except (TypeError, ValueError):
        raise ValueError('Choose a valid date')
    if not 1 <= month <= 12 or not 1900 <= year <= 9998:
        raise ValueError('Choose a valid month and year')

    if preset == 'daily':
        return preset, anchor_date, anchor_date + timedelta(days=1), {}
    if preset == 'weekly':
        monday = anchor_date - timedelta(days=anchor_date.weekday())
        return preset, monday, monday + timedelta(days=7), {}
    if preset == 'monthly':
        start, end = _month_window(year, month)
        return preset, start, end, {}
    if preset == 'quarterly':
        q_month = ((month - 1) // 3) * 3 + 1
        start, _ = _month_window(year, q_month)
        end_month = q_month + 3
        end = date(year + (end_month > 12), ((end_month - 1) % 12) + 1, 1)
        return preset, start, end, {}
    if preset == 'yearly':
        return preset, date(year, 1, 1), date(year + 1, 1, 1), {}
    if preset == 'salary':
        # Salary cycle anchored on the 1st: the cycle containing `anchor`
        # runs from the 1st of its month to the 1st of the next.
        return preset, *_month_window(anchor_date.year, anchor_date.month), {}
    # custom
    try:
        start = date.fromisoformat(request.args.get('start', ''))
        end_inclusive = date.fromisoformat(request.args.get('end', ''))
    except (TypeError, ValueError):
        raise ValueError('Custom periods need start and end dates (YYYY-MM-DD)')
    if end_inclusive < start:
        raise ValueError('End date must not be before start date')
    if (end_inclusive - start).days > 366 * 5:
        raise ValueError('Custom period is too long (maximum 5 years)')
    return preset, start, end_inclusive + timedelta(days=1), {}


def _sum(model_query, column):
    value = model_query.with_entities(db.func.sum(column)).scalar()
    return value if value is not None else ZERO_MONEY


def _breakdown(model, label_column, amount_column, user_id, start, end, extra_filters=()):
    rows = (db.session.query(label_column, db.func.sum(amount_column).label('total'),
                             db.func.count(model.id).label('count'))
            .filter(model.user_id == user_id, model.date >= start, model.date < end,
                    *extra_filters)
            .group_by(label_column)
            .order_by(db.func.sum(amount_column).desc(), label_column)
            .all())
    return [dict(label=label, amount=total, count=count) for label, total, count in rows]


@analytics_bp.get('/analytics')
@jwt_required()
def get_analytics():
    user_id = get_jwt_identity()
    include_savings = request.args.get('includeSavings', '0') == '1'
    try:
        preset, start, end, _meta = _resolve_period()
    except (ValueError, OverflowError) as error:
        return jsonify(error=str(error)), 400

    today = datetime.now().date()
    complete = end <= today + timedelta(days=1) and start <= today
    # A period containing today is in-progress (incomplete) unless it ended.
    if start <= today < end:
        complete = False
    days = (end - start).days

    income_q = Income.query.filter(Income.user_id == user_id,
                                   Income.date >= start, Income.date < end)
    expense_q = Transaction.query.filter(Transaction.user_id == user_id,
                                         Transaction.date >= start, Transaction.date < end)
    total_income = _sum(income_q, Income.amount)
    total_expenses = _sum(expense_q, expense_amount())
    net = total_income - total_expenses

    income_sources = _breakdown(Income, Income.source, Income.amount, user_id, start, end)
    categories = _breakdown(Transaction, Transaction.category, expense_amount(),
                            user_id, start, end)
    payment_methods = _breakdown(Transaction, Transaction.payment_method, expense_amount(),
                                 user_id, start, end)
    income_methods = _breakdown(Income, Income.payment_method, Income.amount,
                                user_id, start, end)

    # Weekday pattern (0=Mon..6=Sun) from recorded dates — actuals only.
    # Dialect-aware: MySQL WEEKDAY() is Mon=0; SQLite strftime('%w') is
    # Sun=0, normalized below. (strftime does not exist on MySQL.)
    is_mysql = db.get_engine().dialect.name == 'mysql'
    if is_mysql:
        weekday_expr = db.func.weekday(Transaction.date)
    else:
        weekday_expr = db.func.strftime('%w', Transaction.date)
    weekday_rows = (db.session.query(weekday_expr, db.func.sum(expense_amount()))
                    .filter(Transaction.user_id == user_id,
                            Transaction.date >= start, Transaction.date < end)
                    .group_by(weekday_expr).all())
    weekday_totals = [ZERO_MONEY] * 7
    for raw_day, total in weekday_rows:
        if total is None:
            continue
        index = int(raw_day) if is_mysql else (int(raw_day) + 6) % 7
        weekday_totals[index] += total

    # Essential vs optional split (same documented essential set as 3.3).
    essential_total = _sum(
        expense_q.filter(db.func.lower(db.func.trim(Transaction.category)).in_(ESSENTIAL_CATEGORIES)),
        expense_amount())
    optional_total = total_expenses - essential_total

    # Recurring vs one-time: expenses whose notes match a schedule title
    # recorded via occurrences carry the schedule title in notes (see
    # schedules._materialize). Match on (title) via ScheduleOccurrence
    # linkage is indirect, so use the documented notes convention plus
    # an explicit join fallback: entries created from schedules have
    # notes == schedule title for the same user.
    schedule_titles = db.session.query(Schedule.title).filter(
        Schedule.user_id == user_id).all()
    recurring_total = ZERO_MONEY
    if schedule_titles:
        titles = [t[0] for t in schedule_titles]
        recurring_total = _sum(
            expense_q.filter(Transaction.notes.in_(titles)), expense_amount())

    # Wallet / account analysis (derived balances as of period end).
    balances = _account_balances(user_id, end - timedelta(days=1))
    accounts = Account.query.filter_by(user_id=user_id).order_by(Account.id).all()
    wallets = []
    for account in accounts:
        balance = balances.get(account.id, ZERO_MONEY)
        entry = dict(id=account.id, name=account.name, kind=account.kind, balance=balance)
        if account.kind == 'savings' and not include_savings:
            entry['balance'] = None  # hidden unless explicitly requested (Module 03)
        wallets.append(entry)
    reserved_by_account = dict(db.session.query(
        SavingsPocket.account_id, db.func.sum(SavingsPocket.reserved_amount)
    ).filter(SavingsPocket.user_id == user_id).group_by(SavingsPocket.account_id).all())
    total_reserved = sum(reserved_by_account.values(), ZERO_MONEY) if include_savings else None

    # Credit utilization + debt (principal/interest kept separate).
    cards = []
    total_outstanding = ZERO_MONEY
    total_limit = ZERO_MONEY
    for card in CreditCard.query.filter_by(user_id=user_id).all():
        charges, payments = _card_totals(user_id, card)
        outstanding = charges - payments
        total_outstanding += outstanding
        total_limit += card.credit_limit
        cards.append(dict(id=card.id, name=card.name, creditLimit=card.credit_limit,
                          outstanding=outstanding,
                          availableCredit=card.credit_limit - outstanding))
    loans = []
    debt_principal = ZERO_MONEY
    debt_interest_repaid = ZERO_MONEY
    for loan in Loan.query.filter_by(user_id=user_id).all():
        repaid_principal, repaid_interest = _loan_totals(user_id, loan)
        outstanding_principal = loan.principal_amount - repaid_principal
        if loan.direction == 'borrowed':
            debt_principal += outstanding_principal
        debt_interest_repaid += repaid_interest
        loans.append(dict(id=loan.id, name=loan.name, direction=loan.direction,
                          principalAmount=loan.principal_amount,
                          repaidPrincipal=repaid_principal, repaidInterest=repaid_interest,
                          outstandingPrincipal=outstanding_principal))

    # Savings contributions in-period: approved goal allocations are the
    # recorded contributions (plans, not forecasts).
    from models import IncomeAllocation, IncomeAllocationLine
    contribution_rows = (db.session.query(
        db.func.sum(IncomeAllocationLine.amount))
        .join(IncomeAllocation, IncomeAllocation.id == IncomeAllocationLine.allocation_id)
        .filter(IncomeAllocation.user_id == user_id,
                IncomeAllocation.status == 'approved',
                IncomeAllocationLine.destination_kind == 'goal',
                IncomeAllocation.approved_at >= start,
                IncomeAllocation.approved_at < end).scalar())
    savings_contributions = contribution_rows if include_savings else None

    goals = []
    if include_savings:
        for goal in SavingGoal.query.filter_by(user_id=user_id).order_by(
                SavingGoal.priority.asc(), SavingGoal.target_date.asc()).all():
            pct = float(((goal.current_amount / goal.target_amount * 100)
                         .quantize(Decimal('0.1')))) if goal.target_amount > 0 else 0.0
            goals.append(dict(id=goal.id, title=goal.title, kind=goal.kind,
                              targetAmount=goal.target_amount,
                              currentAmount=goal.current_amount, progressPercent=pct,
                              completed=goal.completed))

    # Net worth snapshot (assets = account balances + lent outstanding;
    # liabilities = card outstanding + borrowed outstanding). Savings
    # accounts included only when requested; pocket reserves never add.
    asset_accounts = sum((balances.get(a.id, ZERO_MONEY) for a in accounts
                          if include_savings or a.kind != 'savings'), ZERO_MONEY)
    lent_outstanding = sum((l['outstandingPrincipal'] for l in loans
                            if l['direction'] == 'lent'), ZERO_MONEY)
    net_worth = asset_accounts + lent_outstanding - total_outstanding - debt_principal

    return jsonify(
        preset=preset, start=start.isoformat(), endExclusive=end.isoformat(),
        days=days, complete=complete,
        totals=dict(income=total_income, expenses=total_expenses, net=net),
        incomeSources=income_sources, incomeMethods=income_methods,
        categories=categories, paymentMethods=payment_methods,
        weekdayPattern=[dict(weekday=i, amount=weekday_totals[i]) for i in range(7)],
        essentialTotal=essential_total, optionalTotal=optional_total,
        recurringTotal=recurring_total,
        oneTimeTotal=total_expenses - recurring_total,
        wallets=wallets, reservedBalance=total_reserved,
        creditCards=cards, totalCardOutstanding=total_outstanding, totalCreditLimit=total_limit,
        loans=loans, debtPrincipal=debt_principal, debtInterestRepaid=debt_interest_repaid,
        savingsContributions=savings_contributions,
        goals=goals if include_savings else None,
        netWorth=dict(assets=asset_accounts + lent_outstanding,
                      liabilities=total_outstanding + debt_principal,
                      net=net_worth, includesSavingsAccounts=include_savings),
    ), 200
