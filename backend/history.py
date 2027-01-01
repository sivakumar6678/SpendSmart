from datetime import date

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy import func, literal, or_, select, union_all
from sqlalchemy.orm import aliased

from accounts import INTEREST_LABEL, LOAN_METHOD
from extensions import db
from models import (Account, AccountTransfer, Adjustment, Category, Income, IncomeTag, Loan,
                    LoanRepayment, Tag, Transaction, TransactionTag)

history_bp = Blueprint('history', __name__)
PAGE_SIZE = 25


def entry_rows(model, kind, label, user_id):
    subcategory = aliased(Category)
    if model is Transaction:
        # Checkpoint 2.3: refunds surface as type 'refund' with negative
        # signed amount; ordinary expenses stay type 'expense'.
        from sqlalchemy import case
        row_type = case((Transaction.refund_of.isnot(None), literal('refund')),
                        else_=literal('expense'))
        signed = case((Transaction.refund_of.isnot(None), -Transaction.amount),
                      else_=Transaction.amount)
        return select(
            row_type.label('type'), model.id.label('id'), model.date.label('date'),
            label.label('label'), signed.label('amount'), model.notes.label('notes'),
            model.payment_method.label('paymentMethod'), Account.name.label('account'),
            literal(None).label('destination'),
            # AUDIT-R3: account kinds let the client apply the per-visit
            # savings mask consistently (amounts/names hidden while
            # savings are hidden this visit). NULL = unassigned entry.
            Account.kind.label('accountKind'),
            literal(None).label('destinationKind'),
            model.subcategory_id.label('subcategoryId'),
            subcategory.name.label('subcategory'),
        ).select_from(model).outerjoin(
            Account, (Account.id == model.account_id) & (Account.user_id == model.user_id)
        ).outerjoin(
            subcategory, (subcategory.id == model.subcategory_id)
            & (subcategory.user_id == model.user_id)
        ).where(model.user_id == user_id)
    return select(
        literal(kind).label('type'), model.id.label('id'), model.date.label('date'),
        label.label('label'), model.amount.label('amount'), model.notes.label('notes'),
        model.payment_method.label('paymentMethod'), Account.name.label('account'),
        literal(None).label('destination'),
        Account.kind.label('accountKind'),
        literal(None).label('destinationKind'),
        model.subcategory_id.label('subcategoryId'),
        subcategory.name.label('subcategory'),
    ).select_from(model).outerjoin(
        Account, (Account.id == model.account_id) & (Account.user_id == model.user_id)
    ).outerjoin(
        subcategory, (subcategory.id == model.subcategory_id)
        & (subcategory.user_id == model.user_id)
    ).where(model.user_id == user_id)


def interest_rows(user_id):
    """AUDIT-R1: derived loan-interest rows for the combined feed.

    Only the interest portion surfaces (principal never appears as
    income/expense). Paid interest is type 'interest_paid' (label =
    loan name); received interest is type 'interest_received'. The
    account column shows the repayment's account name."""
    from sqlalchemy import case as _case
    row_type = _case((Loan.direction == 'lent', literal('interest_received')),
                     else_=literal('interest_paid'))
    return select(
        row_type.label('type'), LoanRepayment.id.label('id'), LoanRepayment.date.label('date'),
        Loan.name.label('label'), LoanRepayment.interest_amount.label('amount'),
        literal(None).label('notes'), literal(LOAN_METHOD).label('paymentMethod'),
        Account.name.label('account'), literal(None).label('destination'),
        Account.kind.label('accountKind'),
        literal(None).label('destinationKind'),
        literal(None).label('subcategoryId'),
        literal(None).label('subcategory'),
    ).select_from(LoanRepayment).join(
        Loan, (Loan.id == LoanRepayment.loan_id) & (Loan.user_id == LoanRepayment.user_id)
    ).outerjoin(
        Account, (Account.id == LoanRepayment.account_id) & (Account.user_id == LoanRepayment.user_id)
    ).where((LoanRepayment.user_id == user_id) & (LoanRepayment.interest_amount > 0))


def adjustment_rows(user_id):
    """Phase 2.3 remainder: signed balance-only corrections surface as
    type 'adjustment' (label 'Adjustment', signed amount)."""
    return select(
        literal('adjustment').label('type'), Adjustment.id.label('id'),
        Adjustment.date.label('date'), literal('Adjustment').label('label'),
        Adjustment.amount.label('amount'), Adjustment.notes.label('notes'),
        literal(None).label('paymentMethod'), Account.name.label('account'),
        literal(None).label('destination'),
        Account.kind.label('accountKind'), literal(None).label('destinationKind'),
        literal(None).label('subcategoryId'), literal(None).label('subcategory'),
    ).select_from(Adjustment).outerjoin(
        Account, (Account.id == Adjustment.account_id) & (Account.user_id == Adjustment.user_id)
    ).where(Adjustment.user_id == user_id)


def transfer_rows(user_id):
    source = aliased(Account)
    destination = aliased(Account)
    return select(
        literal('transfer').label('type'), AccountTransfer.id.label('id'),
        AccountTransfer.date.label('date'),
        literal('Transfer').label('label'), AccountTransfer.amount.label('amount'),
        literal(None).label('notes'), literal(None).label('paymentMethod'),
        source.name.label('account'), destination.name.label('destination'),
        source.kind.label('accountKind'), destination.kind.label('destinationKind'),
        literal(None).label('subcategoryId'), literal(None).label('subcategory'),
    ).select_from(AccountTransfer).join(
        source, (source.id == AccountTransfer.from_account_id) & (source.user_id == AccountTransfer.user_id)
    ).join(
        destination, (destination.id == AccountTransfer.to_account_id) & (destination.user_id == AccountTransfer.user_id)
    ).where(AccountTransfer.user_id == user_id)


@history_bp.get('/history')
@jwt_required()
def transaction_history():
    user_id = get_jwt_identity()
    term = request.args.get('q', '').strip().lower()
    kind = request.args.get('type', '')
    try:
        page = int(request.args.get('page', 1))
        size = int(request.args.get('size', PAGE_SIZE))
        if not 1 <= size <= 100:
            raise ValueError
        start = date.fromisoformat(request.args['start']) if request.args.get('start') else None
        end = date.fromisoformat(request.args['end']) if request.args.get('end') else None
        if start and end and start > end:
            raise ValueError
    except ValueError:
        return jsonify(error='Enter a valid date range and page'), 400
    if not 1 <= page <= 100_000 or len(term) > 100 or kind not in (
            '', 'earnings', 'spending', 'purchases', 'income', 'expense', 'transfer', 'refund', 'adjustment',
            'interest_paid', 'interest_received'):
        return jsonify(error='Invalid transaction history filters'), 400

    sources = {
        'income': entry_rows(Income, 'income', Income.source, user_id),
        'expense': entry_rows(Transaction, 'expense', Transaction.category, user_id),
        'transfer': transfer_rows(user_id),
        'interest': interest_rows(user_id),
        'adjustment': adjustment_rows(user_id),
    }
    if request.args.get('accountId'):
        try:
            account_id = int(request.args['accountId'])
        except ValueError:
            return jsonify(error='Choose a valid account'), 400
        if not Account.query.filter_by(id=account_id, user_id=user_id).first():
            return jsonify(error='Choose an account you own'), 400
        for key, model in [('income', Income), ('expense', Transaction),
                           ('interest', LoanRepayment), ('adjustment', Adjustment)]:
            sources[key] = sources[key].where(model.account_id == account_id)
        sources['transfer'] = sources['transfer'].where(or_(
            AccountTransfer.from_account_id == account_id, AccountTransfer.to_account_id == account_id))
    # Phase 2.2: ?tag= / ?subcategory= narrow income+expense sources
    # (exact tag match; transfers/interest have no taxonomy).
    tag_filter = request.args.get('tag', '').strip().lower()
    subcategory_filter = request.args.get('subcategory', '')
    if subcategory_filter:
        try:
            sub_id = int(subcategory_filter)
        except ValueError:
            return jsonify(error='Enter a valid subcategory id'), 400
        sources['income'] = sources['income'].where(Income.subcategory_id == sub_id)
        sources['expense'] = sources['expense'].where(Transaction.subcategory_id == sub_id)
        sources['transfer'] = sources['transfer'].where(literal(False))
        sources['interest'] = sources['interest'].where(literal(False))
        sources['adjustment'] = sources['adjustment'].where(literal(False))
    if tag_filter:
        tagged_income = (select(IncomeTag.income_id).join(Tag, Tag.id == IncomeTag.tag_id)
                         .where(Tag.user_id == user_id, func.lower(Tag.name) == tag_filter))
        tagged_expense = (select(TransactionTag.transaction_id).join(Tag, Tag.id == TransactionTag.tag_id)
                          .where(Tag.user_id == user_id, func.lower(Tag.name) == tag_filter))
        sources['income'] = sources['income'].where(Income.id.in_(tagged_income))
        sources['expense'] = sources['expense'].where(Transaction.id.in_(tagged_expense))
        sources['transfer'] = sources['transfer'].where(literal(False))
        sources['interest'] = sources['interest'].where(literal(False))
        sources['adjustment'] = sources['adjustment'].where(literal(False))
    # Report links keep exact labels and derived interest separate from
    # free-text search. A loan name is not its reporting category.
    label = request.args.get('label')
    method = request.args.get('method')
    if label or method:
        if len(label or '') > 255 or len(method or '') > 255:
            return jsonify(error='Invalid report filter'), 400
        if label:
            sources['income'] = sources['income'].where(Income.source == label)
            sources['expense'] = sources['expense'].where(Transaction.category == label)
            if label != INTEREST_LABEL:
                sources['interest'] = sources['interest'].where(literal(False))
        if method:
            sources['income'] = sources['income'].where(Income.payment_method == method)
            sources['expense'] = sources['expense'].where(Transaction.payment_method == method)
            if method != LOAN_METHOD:
                sources['interest'] = sources['interest'].where(literal(False))
        for key in ('transfer', 'adjustment'):
            sources[key] = sources[key].where(literal(False))
    if kind == 'spending':
        selected = union_all(sources['expense'], sources['interest'].where(Loan.direction == 'borrowed'))
    elif kind == 'earnings':
        selected = union_all(sources['income'], sources['interest'].where(Loan.direction == 'lent'))
    elif kind == 'purchases':
        selected = sources['expense']
    elif kind == 'expense':
        selected = sources['expense'].where(Transaction.refund_of.is_(None))
    elif kind == 'refund':
        selected = sources['expense'].where(Transaction.refund_of.isnot(None))
    elif kind == 'income':
        selected = sources['income']
    elif kind == 'transfer':
        selected = sources['transfer']
    elif kind == 'interest_paid':
        selected = sources['interest'].where(Loan.direction == 'borrowed')
    elif kind == 'interest_received':
        selected = sources['interest'].where(Loan.direction == 'lent')
    elif kind == 'adjustment':
        selected = sources['adjustment']
    else:
        selected = union_all(*sources.values())
    rows = selected.subquery()
    query = select(rows)
    if start:
        query = query.where(rows.c.date >= start)
    if end:
        query = query.where(rows.c.date <= end)
    if term:
        query = query.where(or_(*(func.lower(column).contains(term, autoescape=True)
                                  for column in (rows.c.label, rows.c.notes, rows.c.paymentMethod,
                                                 rows.c.account, rows.c.destination))))
    count = db.session.scalar(select(func.count()).select_from(query.subquery()))
    page = min(page, max(1, (count + size - 1) // size))
    page_rows = db.session.execute(
        query.order_by(rows.c.date.desc(), rows.c.type, rows.c.id.desc())
        .offset((page - 1) * size).limit(size)
    ).mappings().all()
    return jsonify(items=[dict(row, date=row.date.isoformat()) for row in page_rows],
                   page=page, size=size, total=count, hasMore=page * size < count)
