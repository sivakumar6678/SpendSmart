"""Checkpoint 4.1: period-aware financial analytics aggregates.

GET /analytics?preset=daily|weekly|monthly|quarterly|yearly|salary|custom
  &month=&year=&start=&end=&includeSavings=0|1

Actual recorded data only — no forecasts. Expense sums always use the
signed refund-aware expression from routes.expense_amount(); income,
transfers, loan principal, card settlements and pocket reservations
never enter income/expense totals (Module 01 safeguards).
AUDIT-R1 (user decision 2026-12-12): derived loan interest joins
period totals exactly once — paid interest under category 'Interest',
received interest under source 'Interest', method 'Loan' for both —
in totals, breakdowns and the weekday pattern (paid interest on its
repayment day; essential/optional split keeps category meaning, so
interest counts as optional). Savings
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

from accounts import INTEREST_LABEL, LOAN_METHOD, _account_balances, _card_totals, _loan_totals
from extensions import db
from models import (Account, CreditCard, CreditCardPayment, Income, Loan, LoanRepayment,
                    SavingsPocket, SavingGoal, Schedule, ScheduleOccurrence, Transaction,
                    UserPreference)
from money import ZERO_MONEY
from routes import (ESSENTIAL_CATEGORIES, _scalar_sum, expense_amount,
                    loan_interest_in_window)

analytics_bp = Blueprint('analytics', __name__)
# AUDIT-R4: salary periods use the authenticated user's persisted anchor.
PRESETS = ('daily', 'weekly', 'monthly', 'quarterly', 'yearly', 'salary', 'custom')


def _month_window(year, month):
    start = date(year, month, 1)
    end = date(year + (month == 12), month % 12 + 1, 1)
    return start, end


def _salary_window(anchor_date, salary_day):
    """Return the [start, end) cycle containing anchor_date."""
    if anchor_date.day >= salary_day:
        start = date(anchor_date.year, anchor_date.month, salary_day)
    elif anchor_date.month == 1:
        start = date(anchor_date.year - 1, 12, salary_day)
    else:
        start = date(anchor_date.year, anchor_date.month - 1, salary_day)
    if start.month == 12:
        end = date(start.year + 1, 1, salary_day)
    else:
        end = date(start.year, start.month + 1, salary_day)
    return start, end


def _resolve_period(user_id):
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
        preference = UserPreference.query.filter_by(user_id=user_id).first()
        salary_day = preference.salary_day if preference else None
        if type(salary_day) is not int or not 1 <= salary_day <= 28:
            raise ValueError('Set a salary day in Settings before using salary-cycle analytics')
        start, end = _salary_window(anchor_date, salary_day)
        return preset, start, end, {'salaryDay': salary_day}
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


def _window_totals(user_id, start, end):
    """Lightweight (income, expenses) for an arbitrary window — used by
    the previous-period comparison (interest folded in, refunds net)."""
    paid_q, received_q = loan_interest_in_window(user_id, LoanRepayment.date, start, end)
    income = _sum(Income.query.filter(Income.user_id == user_id,
                                      Income.date >= start, Income.date < end),
                  Income.amount) + _scalar_sum(received_q)
    expenses = _sum(Transaction.query.filter(Transaction.user_id == user_id,
                                             Transaction.date >= start, Transaction.date < end),
                    expense_amount()) + _scalar_sum(paid_q)
    return income, expenses


def _drilldown(user_id, start, end):
    """Phase 4.2 (user decision 2026-12-12): subcategory breakdowns per
    expense category and income source for the window. Entries without
    a subcategory land in the '(unclassified)' row so level sums always
    reconcile with the parent breakdown. Opt-in via ?drilldown=1 to
    keep the default payload lean; absent/0 returns None."""
    if request.args.get('drilldown', '0') != '1':
        return None
    from models import Category
    def grouped(model, parent_column, signed):
        rows = (db.session.query(parent_column, Transaction.subcategory_id if model is Transaction else Income.subcategory_id,
                                 db.func.sum(signed), db.func.count(model.id))
                .filter(model.user_id == user_id, model.date >= start, model.date < end)
                .group_by(parent_column, model.subcategory_id).all())
        sub_names = {}
        sub_ids = {r[1] for r in rows if r[1]}
        if sub_ids:
            sub_names = {c.id: c.name for c in Category.query.filter(
                Category.id.in_(sub_ids), Category.user_id == user_id).all()}
        grouped_rows = {}
        for parent, sub_id, total, count in rows:
            label = sub_names.get(sub_id, '(unclassified)')
            grouped_rows.setdefault(parent or '', []).append(
                dict(label=label, subcategoryId=sub_id, amount=total or ZERO_MONEY,
                     count=count or 0))
        for subs in grouped_rows.values():
            subs.sort(key=lambda r: (-r['amount'], r['label']))
        return grouped_rows
    return dict(
        expenseSubcategories=grouped(Transaction, Transaction.category, expense_amount()),
        incomeSubcategories=grouped(Income, Income.source, Income.amount))


def _previous_comparison(user_id, start, end, include_savings, cur_income,
                         cur_expenses, cur_net, cur_categories, cur_sources):
    """Phase 4.3: equal-length window immediately before `start`, with
    per-total and per-category/source deltas. `unequal` flags when the
    previous window's completeness differs (in-progress/partial), so
    deltas are never silently compared across unequal footing."""
    length = end - start
    prev_end = start
    prev_start = start - length
    prev_income, prev_expenses = _window_totals(user_id, prev_start, prev_end)
    prev_net = prev_income - prev_expenses
    today = datetime.now().date()
    prev_complete = prev_end <= today  # a fully-past window
    cur_complete = not (start <= today < end or start > today)

    def deltas(current_rows, prev_rows):
        prev_map = {r['label']: r['amount'] for r in prev_rows}
        out = []
        for row in current_rows:
            prev_amount = prev_map.get(row['label'], ZERO_MONEY)
            out.append(dict(label=row['label'], current=row['amount'],
                            previous=prev_amount,
                            delta=row['amount'] - prev_amount))
        for label, amount in prev_map.items():
            if label not in {r['label'] for r in current_rows}:
                out.append(dict(label=label, current=ZERO_MONEY, previous=amount,
                                delta=-amount))
        out.sort(key=lambda r: (-abs(r['delta']), r['label']))
        return out

    prev_categories = _breakdown(Transaction, Transaction.category, expense_amount(),
                                 user_id, prev_start, prev_end)
    paid_q, _ = loan_interest_in_window(user_id, LoanRepayment.date, prev_start, prev_end)
    interest_paid_prev = _scalar_sum(paid_q)
    if interest_paid_prev > 0:
        found = False
        for row in prev_categories:
            if row['label'] == INTEREST_LABEL:
                row['amount'] = (row['amount'] or ZERO_MONEY) + interest_paid_prev
                found = True
        if not found:
            prev_categories.append(dict(label=INTEREST_LABEL, amount=interest_paid_prev, count=0))
    prev_sources = _breakdown(Income, Income.source, Income.amount,
                              user_id, prev_start, prev_end)
    _, received_q = loan_interest_in_window(user_id, LoanRepayment.date, prev_start, prev_end)
    interest_received_prev = _scalar_sum(received_q)
    if interest_received_prev > 0:
        found = False
        for row in prev_sources:
            if row['label'] == INTEREST_LABEL:
                row['amount'] = (row['amount'] or ZERO_MONEY) + interest_received_prev
                found = True
        if not found:
            prev_sources.append(dict(label=INTEREST_LABEL, amount=interest_received_prev, count=0))

    return dict(
        previousStart=prev_start.isoformat(), previousEndExclusive=prev_end.isoformat(),
        previousComplete=prev_complete, currentComplete=cur_complete,
        unequal=(prev_complete != cur_complete),
        previousTotals=dict(income=prev_income, expenses=prev_expenses, net=prev_net),
        deltas=dict(income=cur_income - prev_income, expenses=cur_expenses - prev_expenses,
                    net=cur_net - prev_net),
        categoryDeltas=deltas(cur_categories, prev_categories),
        sourceDeltas=deltas(cur_sources, prev_sources))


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
        preset, start, end, meta = _resolve_period(user_id)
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
    # AUDIT-R1: derived loan interest folded in exactly once per side.
    paid_q, received_q = loan_interest_in_window(user_id, LoanRepayment.date, start, end)
    interest_paid = _scalar_sum(paid_q)
    interest_received = _scalar_sum(received_q)

    total_income = _sum(income_q, Income.amount) + interest_received
    total_expenses = _sum(expense_q, expense_amount()) + interest_paid
    net = total_income - total_expenses

    def fold(rows, label, extra):
        if extra <= 0:
            return rows
        for row in rows:
            if row['label'] == label:
                row['amount'] = (row['amount'] or ZERO_MONEY) + extra
                row['count'] = (row.get('count') or 0) + 1
                return rows
        rows.append(dict(label=label, amount=extra, count=1))
        return rows

    income_sources = _breakdown(Income, Income.source, Income.amount, user_id, start, end)
    fold(income_sources, INTEREST_LABEL, interest_received)
    categories = _breakdown(Transaction, Transaction.category, expense_amount(),
                            user_id, start, end)
    fold(categories, INTEREST_LABEL, interest_paid)
    payment_methods = _breakdown(Transaction, Transaction.payment_method, expense_amount(),
                                 user_id, start, end)
    fold(payment_methods, LOAN_METHOD, interest_paid)
    income_methods = _breakdown(Income, Income.payment_method, Income.amount,
                                user_id, start, end)
    fold(income_methods, LOAN_METHOD, interest_received)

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
    # AUDIT-R1: paid interest lands on its repayment weekday. The
    # weekday function must reference loan_repayments.date here (the
    # Transaction.dated expression above would not render in this FROM).
    if is_mysql:
        interest_weekday_expr = db.func.weekday(LoanRepayment.date)
    else:
        interest_weekday_expr = db.func.strftime('%w', LoanRepayment.date)
    interest_weekday_rows = (db.session.query(interest_weekday_expr, db.func.sum(LoanRepayment.interest_amount))
                             .select_from(LoanRepayment.__table__.join(
                                 Loan.__table__, Loan.id == LoanRepayment.loan_id))
                             .filter(LoanRepayment.user_id == user_id,
                                     Loan.direction == 'borrowed',
                                     LoanRepayment.date >= start, LoanRepayment.date < end)
                             .group_by(interest_weekday_expr).all())
    for raw_day, total in interest_weekday_rows:
        if total is None:
            continue
        index = int(raw_day) if is_mysql else (int(raw_day) + 6) % 7
        weekday_totals[index] += total

    # Essential vs optional split (same documented essential set as 3.3).
    essential_total = _sum(
        expense_q.filter(db.func.lower(db.func.trim(Transaction.category)).in_(ESSENTIAL_CATEGORIES)),
        expense_amount())
    optional_total = total_expenses - essential_total

    # Recurring vs one-time (AUDIT-R2): entries materialized from
    # schedules are identified through the durable occurrence linkage
    # (schedule_occurrences.entry_id), summed with the signed
    # refund-aware expression and restricted to this period by the
    # entry's own date. Unlinked historical rows (backfill could not
    # match unambiguously) are excluded — they surface as one-time.
    from sqlalchemy import case as _case
    recurring_rows = (db.session.query(
        db.func.sum(_case((Transaction.refund_of.isnot(None), -Transaction.amount),
                          else_=Transaction.amount)))
        .join(ScheduleOccurrence,
              (ScheduleOccurrence.entry_id == Transaction.id)
              & (ScheduleOccurrence.entry_kind == 'expense'))
        .join(Schedule, Schedule.id == ScheduleOccurrence.schedule_id)
        .filter(Schedule.user_id == user_id,
                Transaction.user_id == user_id,
                Transaction.date >= start, Transaction.date < end)
        .scalar())
    recurring_total = recurring_rows or ZERO_MONEY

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

    # Credit utilization + debt (AUDIT-R2, user decision 2026-12-12):
    # per-card/per-loan figures below are AS OF period end
    # (endExclusive): charges/refunds and payments/repayments dated
    # < endExclusive count; later activity does not. The `current`
    # block carries today's all-time figures, explicitly labeled.
    from accounts import _signed_charge_amount
    cards = []
    total_outstanding = ZERO_MONEY
    total_limit = ZERO_MONEY
    current_card_outstanding = ZERO_MONEY
    for card in CreditCard.query.filter_by(user_id=user_id).all():
        charges_eop = db.session.query(
            db.func.sum(_signed_charge_amount())).filter(
            Transaction.user_id == user_id, Transaction.card_id == card.id,
            Transaction.date < end).scalar() or ZERO_MONEY
        payments_eop = db.session.query(db.func.sum(CreditCardPayment.amount)).filter(
            CreditCardPayment.user_id == user_id, CreditCardPayment.card_id == card.id,
            CreditCardPayment.date < end).scalar() or ZERO_MONEY
        outstanding = charges_eop - payments_eop
        total_outstanding += outstanding
        total_limit += card.credit_limit
        charges_now, payments_now = _card_totals(user_id, card, date.today())
        current_card_outstanding += charges_now - payments_now
        cards.append(dict(id=card.id, name=card.name, creditLimit=card.credit_limit,
                          outstanding=outstanding,
                          availableCredit=card.credit_limit - outstanding,
                          currentOutstanding=charges_now - payments_now))
    loans = []
    debt_principal = ZERO_MONEY
    debt_interest_repaid = ZERO_MONEY
    current_debt_principal = ZERO_MONEY
    current_lent_outstanding = ZERO_MONEY
    for loan in Loan.query.filter_by(user_id=user_id).all():
        repaid_principal_eop, repaid_interest_eop = db.session.query(
            db.func.sum(LoanRepayment.principal_amount),
            db.func.sum(LoanRepayment.interest_amount)).filter(
            LoanRepayment.user_id == user_id, LoanRepayment.loan_id == loan.id,
            LoanRepayment.date < end).one()
        repaid_principal_eop = repaid_principal_eop or ZERO_MONEY
        repaid_interest_eop = repaid_interest_eop or ZERO_MONEY
        # Loans starting after period end have no period-end footprint.
        outstanding_eop = (ZERO_MONEY if loan.start_date >= end
                           else loan.principal_amount - repaid_principal_eop)
        if loan.direction == 'borrowed':
            debt_principal += outstanding_eop
        debt_interest_repaid += repaid_interest_eop
        repaid_principal, repaid_interest = _loan_totals(user_id, loan, date.today())
        outstanding_now = loan.principal_amount - repaid_principal if loan.start_date <= date.today() else ZERO_MONEY
        if loan.direction == 'borrowed':
            current_debt_principal += outstanding_now
        else:
            current_lent_outstanding += outstanding_now
        loans.append(dict(id=loan.id, name=loan.name, direction=loan.direction,
                          principalAmount=loan.principal_amount,
                          repaidPrincipal=repaid_principal_eop,
                          repaidInterest=repaid_interest_eop,
                          outstandingPrincipal=outstanding_eop,
                          currentOutstandingPrincipal=outstanding_now,
                          currentRepaidInterest=repaid_interest))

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

    # Net worth at period end (AUDIT-R2): assets = account balances as
    # of end-1 day + lent outstanding at period end; liabilities =
    # card outstanding + borrowed outstanding, both as of period end.
    # `current` carries today's snapshot separately, labeled as such.
    asset_accounts = sum((balances.get(a.id, ZERO_MONEY) for a in accounts
                          if include_savings or a.kind != 'savings'), ZERO_MONEY)
    lent_outstanding = sum((l['outstandingPrincipal'] for l in loans
                            if l['direction'] == 'lent'), ZERO_MONEY)
    net_worth = asset_accounts + lent_outstanding - total_outstanding - debt_principal
    today_balances = _account_balances(user_id, today)
    current_assets = sum((today_balances.get(a.id, ZERO_MONEY) for a in accounts
                          if include_savings or a.kind != 'savings'), ZERO_MONEY)
    current_net = (current_assets + current_lent_outstanding
                   - current_card_outstanding - current_debt_principal)
    current_block = dict(
        asOf=today.isoformat(),
        cardOutstanding=current_card_outstanding,
        debtPrincipal=current_debt_principal,
        lentOutstanding=current_lent_outstanding,
        netWorth=current_net,
        includesSavingsAccounts=include_savings)

    # Phase 4.2 (user decision 2026-12-12): additive drill-down +
    # previous-period comparison. Both blocks are opt-in query params;
    # the base payload above is unchanged when they are absent.
    drilldown = _drilldown(user_id, start, end)
    comparison = None
    if request.args.get('compare') == 'previous':
        comparison = _previous_comparison(user_id, start, end, include_savings,
                                          total_income, total_expenses, net,
                                          categories, income_sources)

    from position import budget_performance, movements
    cash_flow = movements(user_id, start, end, total_income, total_expenses)
    return jsonify(
        cashFlow=cash_flow, openingDebt=total_outstanding + debt_principal - cash_flow['debtChange'],
        budgets=budget_performance(user_id, start, end),
        preset=preset, start=start.isoformat(), endExclusive=end.isoformat(),
        salaryDay=meta.get('salaryDay') if preset == 'salary' else None,
        days=days, complete=complete,
        drilldown=drilldown,
        comparison=comparison,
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
        # AUDIT-R2: today's all-time debt snapshot, explicitly current
        # (period-end figures above stay historical).
        current=current_block,
        savingsContributions=savings_contributions,
        goals=goals if include_savings else None,
        netWorth=dict(assets=asset_accounts + lent_outstanding,
                      liabilities=total_outstanding + debt_principal,
                      net=net_worth, includesSavingsAccounts=include_savings),
    ), 200
