"""Phase 4.5 (user decision 2026-12-12): filtered CSV exports per domain.

Server-side CSV (existing transaction export is a client-side overview
summary). Rules:
- Formula-injection escaping on every cell (same rule as the frontend
  overview export).
- Savings privacy (AUDIT-R3): unless ?includeSavings=1, rows linked to
  savings accounts (and goal amounts) are MASKED ('••••••') — never
  silently dropped, so row counts stay reconcilable.
- Bounded: same pagination bounds (default 200, max 500 per page;
  ?page= walks pages) — exports never stream unbounded.
- Exact money strings (two decimals) via the JSON provider conventions;
  amounts signed exactly as stored (refunds negative in transactions).
"""
from flask import Blueprint, Response, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from accounts import _account_balances, _card_view, _loan_totals, _statement_cycle
from extensions import db
from models import (Account, Budget, CreditCard, Income, Loan, LoanRepayment,
                    SavingGoal, Transaction)
from money import ZERO_MONEY
from routes import _budget_window, _get_budget_spent, expense_amount

exports_bp = Blueprint('exports', __name__)
MASK = '••••••'


def _cell(value):
    text = '' if value is None else str(value)
    # Formula-injection guard for free-text cells. Numeric strings
    # (exact money from _money, ids, percents) are safe and must NOT be
    # apostrophe-prefixed (that would corrupt negative amounts).
    from decimal import Decimal as _Dec, InvalidOperation as _Inv
    try:
        _Dec(text)
        return text.replace('"', '""')
    except _Inv:
        pass
    if text[:1] in ('=', '+', '@', '-', '\t', '\r'):
        return "'" + text.replace('"', '""')
    return text.replace('"', '""')


def _money(value):
    if value is None:
        return ''
    return format(value, '.2f')


def _csv_response(filename, header, rows):
    lines = [','.join(f'"{_cell(h)}"' for h in header)]
    for row in rows:
        lines.append(','.join(f'"{_cell(v)}"' for v in row))
    body = '\r\n'.join(lines) + '\r\n'
    return Response(body, mimetype='text/csv; charset=utf-8',
                    headers={'Content-Disposition': f'attachment; filename="{filename}"'})


def _page():
    try:
        page = int(request.args.get('page', 1))
        limit = int(request.args.get('limit', 200))
    except ValueError:
        return None
    if not 1 <= page <= 10000 or not 1 <= limit <= 500:
        return None
    return (page - 1) * limit, limit


def _include_savings():
    return request.args.get('includeSavings', '0') == '1'


def _savings_account_ids(user_id):
    return {a.id for a in Account.query.filter_by(user_id=user_id, kind='savings').all()}


@exports_bp.get('/exports/transactions.csv')
@jwt_required()
def export_transactions():
    user_id = get_jwt_identity()
    paging = _page()
    if paging is None:
        return Response('{"error":"Use page 1..10000 and limit 1..500"}',
                        status=400, mimetype='application/json')
    offset, limit = paging
    include = _include_savings()
    savings_ids = _savings_account_ids(user_id)
    accounts = {a.id: a.name for a in Account.query.filter_by(user_id=user_id).all()}
    from taxonomy import tags_map
    query = Transaction.query.filter_by(user_id=user_id)
    if request.args.get('category'):
        query = query.filter(Transaction.category == request.args['category'])
    if request.args.get('start'):
        query = query.filter(Transaction.date >= request.args['start'])
    if request.args.get('end'):
        query = query.filter(Transaction.date <= request.args['end'])
    entries = query.order_by(Transaction.date, Transaction.id).offset(offset).limit(limit).all()
    tag_map = tags_map(user_id, Transaction, [e.id for e in entries])
    rows = []
    for e in entries:
        masked = (not include) and e.account_id in savings_ids
        rows.append([
            e.id, e.date.isoformat(), e.category,
            '' if e.subcategory_id is None else e.subcategory_id,
            ';'.join(tag_map.get(e.id, [])),
            MASK if masked else _money(-e.amount if e.refund_of else e.amount),
            'refund' if e.refund_of else 'expense',
            MASK if masked else accounts.get(e.account_id, ''),
            e.payment_method, e.notes or '',
        ])
    return _csv_response('transactions.csv',
                         ['id', 'date', 'category', 'subcategory_id', 'tags',
                          'amount', 'type', 'account', 'payment_method', 'notes'], rows)


@exports_bp.get('/exports/income.csv')
@jwt_required()
def export_income():
    user_id = get_jwt_identity()
    paging = _page()
    if paging is None:
        return Response('{"error":"Use page 1..10000 and limit 1..500"}',
                        status=400, mimetype='application/json')
    offset, limit = paging
    include = _include_savings()
    savings_ids = _savings_account_ids(user_id)
    accounts = {a.id: a.name for a in Account.query.filter_by(user_id=user_id).all()}
    from taxonomy import tags_map
    entries = (Income.query.filter_by(user_id=user_id)
               .order_by(Income.date, Income.id).offset(offset).limit(limit).all())
    tag_map = tags_map(user_id, Income, [e.id for e in entries])
    rows = [[
        e.id, e.date.isoformat(), e.source,
        '' if e.subcategory_id is None else e.subcategory_id,
        ';'.join(tag_map.get(e.id, [])),
        MASK if ((not include) and e.account_id in savings_ids) else _money(e.amount),
        MASK if ((not include) and e.account_id in savings_ids) else accounts.get(e.account_id, ''),
        e.payment_method, e.notes or '',
    ] for e in entries]
    return _csv_response('income.csv',
                         ['id', 'date', 'source', 'subcategory_id', 'tags',
                          'amount', 'account', 'payment_method', 'notes'], rows)


@exports_bp.get('/exports/budgets.csv')
@jwt_required()
def export_budgets():
    user_id = get_jwt_identity()
    paging = _page()
    if paging is None:
        return Response('{"error":"Use page 1..10000 and limit 1..500"}',
                        status=400, mimetype='application/json')
    offset, limit = paging
    budgets = (Budget.query.filter_by(user_id=user_id)
               .order_by(Budget.period_start, Budget.id).offset(offset).limit(limit).all())
    rows = []
    for b in budgets:
        start, end = _budget_window(b)
        spent = _get_budget_spent(user_id, b)
        carried = b.carried_from_previous or ZERO_MONEY
        rows.append([
            b.id, b.category or 'Total', b.subcategory_id or '', b.account_id or '',
            b.period_kind, start.isoformat(), end.isoformat(), b.event_label or '',
            _money(b.amount), _money(carried), _money(b.amount + carried),
            _money(spent), _money(b.amount + carried - spent),
        ])
    return _csv_response('budgets.csv',
                         ['id', 'category', 'subcategory_id', 'account_id', 'period_kind',
                          'period_start', 'period_end', 'event_label', 'amount',
                          'carried_from_previous', 'effective_limit', 'spent', 'remaining'], rows)


@exports_bp.get('/exports/goals.csv')
@jwt_required()
def export_goals():
    user_id = get_jwt_identity()
    paging = _page()
    if paging is None:
        return Response('{"error":"Use page 1..10000 and limit 1..500"}',
                        status=400, mimetype='application/json')
    offset, limit = paging
    include = _include_savings()
    goals = (SavingGoal.query.filter_by(user_id=user_id)
             .order_by(SavingGoal.priority, SavingGoal.target_date)
             .offset(offset).limit(limit).all())
    rows = [[
        g.id, g.title, g.kind, g.priority,
        MASK if not include else _money(g.target_amount),
        MASK if not include else _money(g.current_amount),
        g.target_date.isoformat(), g.completed, g.pocket_id or '', g.account_id or '',
    ] for g in goals]
    return _csv_response('goals.csv',
                         ['id', 'title', 'kind', 'priority', 'target_amount',
                          'current_amount', 'target_date', 'completed', 'pocket_id', 'account_id'], rows)


@exports_bp.get('/exports/cards.csv')
@jwt_required()
def export_cards():
    user_id = get_jwt_identity()
    paging = _page()
    if paging is None:
        return Response('{"error":"Use page 1..10000 and limit 1..500"}',
                        status=400, mimetype='application/json')
    offset, limit = paging
    cards = (CreditCard.query.filter_by(user_id=user_id).order_by(CreditCard.name)
             .offset(offset).limit(limit).all())
    rows = []
    for c in cards:
        bill = _card_view(user_id, c)
        charges, payments = bill['totalCharges'], bill['totalPayments']
        rows.append([c.id, c.name, _money(c.credit_limit), c.statement_day, c.due_day,
                     str(c.min_due_percent) if c.min_due_percent is not None else '5.000',
                     _money(charges), _money(payments), _money(charges - payments),
                     'Pay Later' if c.pay_later else 'Credit card', bill['billedDate'],
                     _money(bill['billedAmount']), _money(bill['unbilledAmount']),
                     _money(bill['minimumDue']), _money(bill['totalDue']), bill['dueDate'], bill['status']])
    return _csv_response('cards.csv',
                         ['id', 'name', 'credit_limit', 'statement_day', 'due_day',
                          'min_due_percent', 'total_charges', 'total_payments', 'outstanding',
                          'type', 'statement_date', 'billed', 'unbilled', 'minimum_remaining',
                          'total_remaining', 'due_date', 'status'], rows)


@exports_bp.get('/exports/loans.csv')
@jwt_required()
def export_loans():
    user_id = get_jwt_identity()
    paging = _page()
    if paging is None:
        return Response('{"error":"Use page 1..10000 and limit 1..500"}',
                        status=400, mimetype='application/json')
    offset, limit = paging
    loans = (Loan.query.filter_by(user_id=user_id).order_by(Loan.name)
             .offset(offset).limit(limit).all())
    rows = []
    for loan in loans:
        from datetime import date
        repaid_principal, repaid_interest = _loan_totals(user_id, loan, date.today())
        rows.append([loan.id, loan.name, loan.direction, _money(loan.principal_amount),
                     str(loan.annual_rate), loan.start_date.isoformat(),
                     _money(repaid_principal), _money(repaid_interest),
                     _money(loan.principal_amount - repaid_principal if loan.start_date <= date.today() else ZERO_MONEY),
                     loan.next_due.isoformat() if loan.next_due else ''])
    return _csv_response('loans.csv',
                         ['id', 'name', 'direction', 'principal_amount', 'annual_rate',
                          'start_date', 'repaid_principal', 'repaid_interest',
                          'outstanding_principal', 'next_due'], rows)


@exports_bp.get('/exports/accounts.csv')
@jwt_required()
def export_accounts():
    user_id = get_jwt_identity()
    paging = _page()
    if paging is None:
        return Response('{"error":"Use page 1..10000 and limit 1..500"}',
                        status=400, mimetype='application/json')
    offset, limit = paging
    include = _include_savings()
    from datetime import date as _date
    balances = _account_balances(user_id, _date.today())
    accounts = (Account.query.filter_by(user_id=user_id).order_by(Account.id)
                .offset(offset).limit(limit).all())
    rows = [[
        a.id, a.name, a.kind, _money(a.opening_balance),
        MASK if (a.kind == 'savings' and not include) else _money(balances.get(a.id, ZERO_MONEY)),
    ] for a in accounts]
    return _csv_response('accounts.csv',
                         ['id', 'name', 'kind', 'opening_balance', 'balance'], rows)
