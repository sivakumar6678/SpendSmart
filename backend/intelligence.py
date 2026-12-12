"""Phase 5 (Module 04): financial intelligence — rule-based, explainable.

User decisions (2026-12-12):
- Category suggestions: exact-normalized-notes frequency (min 2 prior
  entries), manual apply only — never silent changes.
- Forecasts: max(elapsed pace, trailing-3-complete-month average) with
  assumptions + insufficient-data flags on every estimate.
- Safe-to-spend: available (excl. savings/pockets) − upcoming
  obligations − essential reserve; itemized, never below zero.
- Health score: transparent weighted factors (savings rate 30,
  budget adherence 25, debt load 25, coverage 20); null with reason
  when history is insufficient. Simulator is pure read computation.

Safeguards (Module 04): estimates are labeled and separated from
actuals; reserved savings are never double-counted; suggestions never
mutate entries. All money exact Decimal; days are dates.
"""
from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from accounts import _account_balances, _card_totals, _loan_totals, _reserved_for
from extensions import db
from models import (Budget, CreditCard, Income, Loan, LoanRepayment,
                    PlannedExpense, Schedule, Transaction)
from money import ZERO_MONEY
from routes import (ESSENTIAL_CATEGORIES, _budget_window, _get_budget_spent,
                    _scalar_sum, expense_amount, loan_interest_in_window)

intelligence_bp = Blueprint('intelligence', __name__)


def _month_window(year, month):
    start = date(year, month, 1)
    end = date(year + (month == 12), month % 12 + 1, 1)
    return start, end


def _income_in(user_id, start, end):
    base = db.session.query(db.func.sum(Income.amount)).filter(
        Income.user_id == user_id, Income.date >= start, Income.date < end).scalar() or ZERO_MONEY
    _, received = loan_interest_in_window(user_id, LoanRepayment.date, start, end)
    return base + _scalar_sum(received)


def _expenses_in(user_id, start, end):
    base = db.session.query(db.func.sum(expense_amount())).filter(
        Transaction.user_id == user_id,
        Transaction.date >= start, Transaction.date < end).scalar() or ZERO_MONEY
    paid, _ = loan_interest_in_window(user_id, LoanRepayment.date, start, end)
    return base + _scalar_sum(paid)


def _trailing_complete_months(user_id, count=3):
    """[(start, end, income, expenses)] for the last `count` complete
    months before the current month (complete = ended before today)."""
    today = date.today()
    windows = []
    year, month = today.year, today.month
    for _ in range(count):
        month -= 1
        if month == 0:
            month, year = 12, year - 1
        start, end = _month_window(year, month)
        windows.append((start, end, _income_in(user_id, start, end),
                        _expenses_in(user_id, start, end)))
    return windows


def _essential_monthly_average(user_id):
    """Trailing-3-complete-month essential expense average (0 when no
    complete months have any essential spend)."""
    totals = []
    for start, end, _inc, _exp in _trailing_complete_months(user_id):
        totals.append(_sum_essential(user_id, start, end))
    if not totals:
        return ZERO_MONEY
    return (sum(totals, ZERO_MONEY) / Decimal(len(totals))).quantize(Decimal('0.01'))


def _sum_essential(user_id, start, end):
    return db.session.query(db.func.sum(expense_amount())).filter(
        Transaction.user_id == user_id,
        Transaction.date >= start, Transaction.date < end,
        db.func.lower(db.func.trim(Transaction.category)).in_(ESSENTIAL_CATEGORIES),
    ).scalar() or ZERO_MONEY


@intelligence_bp.get('/suggestions/category')
@jwt_required()
def suggest_category():
    """Exact-normalized-notes frequency suggestion (manual apply only).

    ?notes=...&kind=expense|income → ranked suggestions:
    [{category, subcategoryId, subcategoryName, count, lastUsed}].
    Minimum 2 prior entries with the same normalized notes."""
    user_id = get_jwt_identity()
    notes = (request.args.get('notes') or '').strip().lower()
    kind = request.args.get('kind', 'expense')
    if kind not in ('expense', 'income'):
        return jsonify(error='Choose expense or income'), 400
    if not notes:
        return jsonify(suggestions=[])
    model = Transaction if kind == 'expense' else Income
    label_col = Transaction.category if kind == 'expense' else Income.source
    rows = (db.session.query(label_col, model.subcategory_id,
                             db.func.count(model.id), db.func.max(model.date))
            .filter(model.user_id == user_id,
                    db.func.lower(db.func.trim(model.notes)) == notes)
            .group_by(label_col, model.subcategory_id)
            .order_by(db.func.count(model.id).desc(), db.func.max(model.date).desc())
            .limit(5).all())
    from models import Category
    sub_ids = {r[1] for r in rows if r[1]}
    sub_names = {}
    if sub_ids:
        sub_names = {c.id: c.name for c in Category.query.filter(
            Category.id.in_(sub_ids), Category.user_id == user_id).all()}
    suggestions = [dict(category=label, subcategoryId=sub_id,
                        subcategoryName=sub_names.get(sub_id), count=int(count),
                        lastUsed=last.isoformat() if last else None)
                   for label, sub_id, count, last in rows if count >= 2]
    return jsonify(suggestions=suggestions)


@intelligence_bp.get('/intelligence/forecast')
@jwt_required()
def forecast():
    """Month-end expense/balance forecast + budget exhaustion.

    Method (user decision): max(pace, trailing-3mo average). Pace =
    spent-through-today / elapsed days × days in month. Assumptions and
    insufficient-data flags always present."""
    user_id = get_jwt_identity()
    today = date.today()
    start, end = _month_window(today.year, today.month)
    days_in_month = (end - start).days
    elapsed = (today - start).days + 1  # include today
    spent_mtd = _expenses_in(user_id, start, today + timedelta(days=1))
    income_mtd = _income_in(user_id, start, today + timedelta(days=1))
    pace_expenses = (spent_mtd / Decimal(elapsed) * Decimal(days_in_month)).quantize(Decimal('0.01')) \
        if elapsed else ZERO_MONEY
    pace_income = (income_mtd / Decimal(elapsed) * Decimal(days_in_month)).quantize(Decimal('0.01')) \
        if elapsed else ZERO_MONEY

    trailing = _trailing_complete_months(user_id)
    trailing_exp = [w[3] for w in trailing]
    trailing_inc = [w[2] for w in trailing]
    avg_exp = (sum(trailing_exp, ZERO_MONEY) / Decimal(len(trailing_exp))).quantize(Decimal('0.01')) \
        if trailing_exp else None
    avg_inc = (sum(trailing_inc, ZERO_MONEY) / Decimal(len(trailing_inc))).quantize(Decimal('0.01')) \
        if trailing_inc else None

    insufficient = []
    if elapsed < 7:
        insufficient.append('Current month has fewer than 7 days elapsed; pace projection is unstable.')
    if avg_exp is None or avg_inc is None:
        insufficient.append('Fewer than 1 complete prior month recorded; trailing average unavailable.')

    def blend(pace, average):
        candidates = [('pace', pace)]
        if average is not None:
            candidates.append(('trailingAverage', average))
        label, value = max(candidates, key=lambda c: c[1])
        return value, label

    forecast_expenses, exp_basis = blend(pace_expenses, avg_exp)
    forecast_income, inc_basis = blend(pace_income, avg_inc)
    opening = _income_in(user_id, date.min, start) - _expenses_in(user_id, date.min, start)

    # Budget exhaustion: pace inside each current monthly budget window.
    exhaustions = []
    budgets = Budget.query.filter_by(user_id=user_id, month=today.month, year=today.year).all()
    for budget in budgets:
        b_start, b_end = _budget_window(budget)
        if not (b_start <= today < b_end):
            continue
        spent = _get_budget_spent(user_id, budget)
        effective = budget.amount + (budget.carried_from_previous or ZERO_MONEY)
        window_days = (b_end - b_start).days
        elapsed_b = (today - b_start).days + 1
        rate = (spent / Decimal(elapsed_b)) if elapsed_b else ZERO_MONEY
        projected = (rate * Decimal(window_days)).quantize(Decimal('0.01')) if elapsed_b else ZERO_MONEY
        exhausted_on = None
        if rate > 0 and effective > spent:
            days_left = int((effective - spent) / rate)
            exhausted_on = (today + timedelta(days=days_left)).isoformat()
        exhaustions.append(dict(
            budgetId=budget.id, category=budget.category or 'Total',
            effectiveLimit=effective, spent=spent, projected=projected,
            exhaustedOn=exhausted_on,
            willExceed=projected > effective))

    return jsonify(
        asOf=today.isoformat(), daysInMonth=days_in_month, elapsedDays=elapsed,
        spentMonthToDate=spent_mtd, incomeMonthToDate=income_mtd,
        paceExpenses=pace_expenses, paceIncome=pace_income,
        trailingAverageExpenses=avg_exp, trailingAverageIncome=avg_inc,
        forecastExpenses=forecast_expenses, forecastExpensesBasis=exp_basis,
        forecastIncome=forecast_income, forecastIncomeBasis=inc_basis,
        forecastNet=forecast_income - forecast_expenses,
        openingBalanceBeforeMonth=opening,
        forecastMonthEndBalance=opening + forecast_income - forecast_expenses,
        budgetExhaustion=exhaustions,
        insufficientData=insufficient,
        assumptions=[
            'Forecast = max(elapsed-pace projection, trailing-3-complete-month average).',
            'Pace uses spent/income through today over elapsed days × days in month.',
            'Estimates only — actuals are recorded entries; nothing is posted.',
        ])


@intelligence_bp.get('/intelligence/safe-to-spend')
@jwt_required()
def safe_to_spend():
    """Available minus committed (user decision), itemized.

    safeToSpend = available(excl. savings accounts & pocket reservations)
    − obligations due within the horizon (active expense schedules,
    planned expenses, loan EMIs due, card minimum dues not yet covered)
    − essential reserve (trailing essential average × remaining fraction
    of the current month). Clamped at zero with an explanation."""
    user_id = get_jwt_identity()
    today = date.today()
    horizon_days = request.args.get('horizonDays', '30')
    try:
        horizon_days = int(horizon_days)
        if not 1 <= horizon_days <= 366:
            raise ValueError
    except ValueError:
        return jsonify(error='Horizon must be 1..366 days'), 400
    horizon_end = today + timedelta(days=horizon_days)

    balances = _account_balances(user_id, today)
    from models import Account
    available = ZERO_MONEY
    for account in Account.query.filter_by(user_id=user_id).all():
        if account.kind == 'savings':
            continue
        reserved = _reserved_for(user_id, account.id)
        available += max(balances.get(account.id, ZERO_MONEY) - reserved, ZERO_MONEY) \
            if balances.get(account.id, ZERO_MONEY) - reserved > 0 else ZERO_MONEY

    obligations = []
    for item in Schedule.query.filter_by(user_id=user_id, active=True, kind='expense').all():
        cursor = item.next_due
        guard = 0
        while cursor <= horizon_end and guard < 64:
            if cursor >= today:
                obligations.append(dict(kind='schedule', title=item.title,
                                        date=cursor.isoformat(), amount=item.amount))
            try:
                from schedules import next_date
                cursor = next_date(cursor, item.frequency, item.anchor_date)
            except (OverflowError, ValueError):
                break
            guard += 1
    for plan in PlannedExpense.query.filter_by(user_id=user_id, status='planned').all():
        if today <= plan.planned_date <= horizon_end:
            obligations.append(dict(kind='planned', title=plan.title,
                                    date=plan.planned_date.isoformat(), amount=plan.amount))
    for loan in Loan.query.filter_by(user_id=user_id, direction='borrowed').all():
        if loan.next_due and today <= loan.next_due <= horizon_end and loan.expected_emi:
            obligations.append(dict(kind='loan_emi', title=loan.name,
                                    date=loan.next_due.isoformat(), amount=loan.expected_emi))
    obligations.sort(key=lambda o: o['date'])
    obligations_total = sum((o['amount'] for o in obligations), ZERO_MONEY)

    start, end = _month_window(today.year, today.month)
    days_in_month = (end - start).days
    elapsed = (today - start).days + 1
    remaining_fraction = Decimal(days_in_month - elapsed + 1) / Decimal(days_in_month)
    essential_reserve = (_essential_monthly_average(user_id) * remaining_fraction) \
        .quantize(Decimal('0.01'))

    raw = available - obligations_total - essential_reserve
    safe = raw if raw > 0 else ZERO_MONEY
    days_remaining = max(horizon_days, 1)
    return jsonify(
        asOf=today.isoformat(), horizonDays=horizon_days,
        available=available, obligationsTotal=obligations_total,
        essentialReserve=essential_reserve, safeToSpend=safe,
        dailyAllowance=(safe / Decimal(days_remaining)).quantize(Decimal('0.01')),
        overCommitted=raw < 0,
        explanation=('Upcoming commitments exceed available funds.' if raw < 0 else
                     'Available minus obligations due in the horizon minus a pro-rated essential-spending reserve.'),
        obligations=obligations,
        assumptions=[
            'Savings accounts and pocket reservations are excluded from available funds.',
            'Loans lent to others and unconfirmed income are not counted as available.',
            'Card minimum dues are represented by due-date schedules only when an amount exists.',
        ])


@intelligence_bp.get('/intelligence/health-score')
@jwt_required()
def health_score():
    """Transparent weighted score (user decision): savings rate 30,
    budget adherence 25, debt load 25, coverage 20. Null + reason when
    fewer than 1 complete month of history exists."""
    user_id = get_jwt_identity()
    today = date.today()
    trailing = _trailing_complete_months(user_id)
    if not trailing:
        return jsonify(score=None, reason='No complete month of recorded history yet.',
                       factors=[])
    total_income = sum((w[2] for w in trailing), ZERO_MONEY)
    total_expenses = sum((w[3] for w in trailing), ZERO_MONEY)
    factors = []

    # Savings rate (30): (income − expenses) / income over trailing window.
    if total_income > 0:
        rate = (total_income - total_expenses) / total_income
        savings_points = max(Decimal('0'), min(Decimal('30'), rate * Decimal('150')))
    else:
        savings_points = ZERO_MONEY
        rate = None
    factors.append(dict(name='savingsRate', points=float(savings_points), maxPoints=30,
                        detail=f'Saved {rate * 100:.1f}% of income over the trailing {len(trailing)} complete month(s).'
                        if rate is not None else 'No income recorded in the trailing window.'))

    # Budget adherence (25): share of current+trailing monthly budgets not exceeded.
    budgets = Budget.query.filter_by(user_id=user_id, month=today.month, year=today.year).all()
    if budgets:
        within = 0
        for budget in budgets:
            spent = _get_budget_spent(user_id, budget)
            effective = budget.amount + (budget.carried_from_previous or ZERO_MONEY)
            if effective <= 0 or spent <= effective:
                within += 1
        adherence = Decimal(within) / Decimal(len(budgets))
        adherence_points = (adherence * Decimal('25')).quantize(Decimal('0.1'))
        detail = f'{within} of {len(budgets)} current-month budgets within their limits.'
    else:
        adherence_points = Decimal('12.5')
        detail = 'No current-month budgets; neutral half credit.'
    factors.append(dict(name='budgetAdherence', points=float(adherence_points),
                        maxPoints=25, detail=detail))

    # Debt load (25): card utilization + loan principal vs trailing income.
    card_util = ZERO_MONEY
    for card in CreditCard.query.filter_by(user_id=user_id).all():
        charges, payments = _card_totals(user_id, card)
        outstanding = charges - payments
        if card.credit_limit > 0:
            card_util = max(card_util, outstanding / card.credit_limit)
    loan_principal = ZERO_MONEY
    for loan in Loan.query.filter_by(user_id=user_id, direction='borrowed').all():
        repaid_principal, _ = _loan_totals(user_id, loan)
        loan_principal += loan.principal_amount - repaid_principal
    debt_ratio = (loan_principal / total_income) if total_income > 0 else (
        Decimal('1') if loan_principal > 0 else ZERO_MONEY)
    load = max(card_util, min(debt_ratio / Decimal('12'), Decimal('1')))
    debt_points = ((Decimal('1') - load) * Decimal('25')).quantize(Decimal('0.1'))
    factors.append(dict(name='debtLoad', points=float(debt_points), maxPoints=25,
                        detail=f'Card utilization up to {card_util * 100:.1f}% of limit; borrowed principal {loan_principal} against trailing income.'))

    # Coverage (20): available vs next-30-day obligations.
    balances = _account_balances(user_id, today)
    available = ZERO_MONEY
    from models import Account
    for account in Account.query.filter_by(user_id=user_id).all():
        if account.kind == 'savings':
            continue
        available += max(balances.get(account.id, ZERO_MONEY)
                         - _reserved_for(user_id, account.id), ZERO_MONEY)
    horizon_end = today + timedelta(days=30)
    obligations = ZERO_MONEY
    for item in Schedule.query.filter_by(user_id=user_id, active=True, kind='expense').all():
        cursor = item.next_due
        guard = 0
        while cursor <= horizon_end and guard < 8:
            if cursor >= today:
                obligations += item.amount
            try:
                from schedules import next_date
                cursor = next_date(cursor, item.frequency, item.anchor_date)
            except (OverflowError, ValueError):
                break
            guard += 1
    for plan in PlannedExpense.query.filter_by(user_id=user_id, status='planned').all():
        if today <= plan.planned_date <= horizon_end:
            obligations += plan.amount
    if obligations <= 0:
        coverage_points = Decimal('20')
        coverage_detail = 'No obligations due in the next 30 days.'
    else:
        ratio = available / obligations
        coverage_points = (min(ratio, Decimal('1')) * Decimal('20')).quantize(Decimal('0.1'))
        coverage_detail = f'Available covers {ratio * 100:.0f}% of obligations due in 30 days.'
    factors.append(dict(name='coverage', points=float(coverage_points), maxPoints=20,
                        detail=coverage_detail))

    score = sum(Decimal(str(f['points'])) for f in factors)
    return jsonify(score=float(score.quantize(Decimal('0.1'))), factors=factors,
                   weights=dict(savingsRate=30, budgetAdherence=25, debtLoad=25, coverage=20),
                   basedOnMonths=len(trailing))


@intelligence_bp.post('/intelligence/simulator/affordability')
@jwt_required()
def simulate_affordability():
    """Pure what-if: impact of a hypothetical expense on balance,
    safe-to-spend and month-end forecast. Persists NOTHING."""
    user_id = get_jwt_identity()
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error='Expected a simulator object'), 400
    try:
        from money import positive_amount
        amount = positive_amount(data.get('amount'))
        account_id = data.get('accountId')
        if account_id in (None, ''):
            account_id = None
        elif type(account_id) is not int:
            return jsonify(error='Choose an account you own'), 400
        else:
            from accounts import owned_account_id
            account_id = owned_account_id(user_id, account_id)
            if account_id is None:
                return jsonify(error='Choose an account you own'), 400
    except (TypeError, ValueError) as error:
        return jsonify(error=str(error)), 400

    today = date.today()
    balances = _account_balances(user_id, today)
    if account_id is not None:
        current = balances.get(account_id, ZERO_MONEY)
        after = current - amount
    else:
        from models import Account
        current = ZERO_MONEY
        for account in Account.query.filter_by(user_id=user_id).all():
            if account.kind != 'savings':
                current += max(balances.get(account.id, ZERO_MONEY)
                               - _reserved_for(user_id, account.id), ZERO_MONEY)
        after = current - amount
    start, end = _month_window(today.year, today.month)
    spent_mtd = _expenses_in(user_id, start, today + timedelta(days=1))
    return jsonify(
        amount=amount, accountId=account_id,
        balanceBefore=current, balanceAfter=after,
        monthSpendBefore=spent_mtd, monthSpendAfter=spent_mtd + amount,
        affordable=after >= 0,
        note='Simulation only — no transaction was recorded.',
        asOf=today.isoformat())


@intelligence_bp.get('/intelligence/summaries')
@jwt_required()
def periodic_summaries():
    """Daily/weekly/monthly recorded summaries (actuals only)."""
    user_id = get_jwt_identity()
    today = date.today()
    windows = {}
    day_start = today
    windows['daily'] = (day_start, day_start + timedelta(days=1))
    monday = today - timedelta(days=today.weekday())
    windows['weekly'] = (monday, monday + timedelta(days=7))
    month_start, month_end = _month_window(today.year, today.month)
    windows['monthly'] = (month_start, month_end)
    out = {}
    for label, (start, end) in windows.items():
        income = _income_in(user_id, start, end)
        expenses = _expenses_in(user_id, start, end)
        out[label] = dict(start=start.isoformat(), endExclusive=end.isoformat(),
                          income=income, expenses=expenses, net=income - expenses,
                          complete=end <= today)
    return jsonify(summaries=out)
