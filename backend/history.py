from datetime import date

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy import func, literal, or_, select, union_all
from sqlalchemy.orm import aliased

from extensions import db
from models import Account, AccountTransfer, Income, Transaction

history_bp = Blueprint('history', __name__)
PAGE_SIZE = 25


def entry_rows(model, kind, label, user_id):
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
        ).select_from(model).outerjoin(
            Account, (Account.id == model.account_id) & (Account.user_id == model.user_id)
        ).where(model.user_id == user_id)
    return select(
        literal(kind).label('type'), model.id.label('id'), model.date.label('date'),
        label.label('label'), model.amount.label('amount'), model.notes.label('notes'),
        model.payment_method.label('paymentMethod'), Account.name.label('account'),
        literal(None).label('destination'),
    ).select_from(model).outerjoin(
        Account, (Account.id == model.account_id) & (Account.user_id == model.user_id)
    ).where(model.user_id == user_id)


def transfer_rows(user_id):
    source = aliased(Account)
    destination = aliased(Account)
    return select(
        literal('transfer').label('type'), AccountTransfer.id, AccountTransfer.date,
        literal('Transfer').label('label'), AccountTransfer.amount,
        literal(None).label('notes'), literal(None).label('paymentMethod'),
        source.name.label('account'), destination.name.label('destination'),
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
        start = date.fromisoformat(request.args['start']) if request.args.get('start') else None
        end = date.fromisoformat(request.args['end']) if request.args.get('end') else None
        if start and end and start > end:
            raise ValueError
    except ValueError:
        return jsonify(error='Enter a valid date range and page'), 400
    if not 1 <= page <= 100_000 or len(term) > 100 or kind not in ('', 'income', 'expense', 'transfer', 'refund'):
        return jsonify(error='Invalid transaction history filters'), 400

    sources = {
        'income': entry_rows(Income, 'income', Income.source, user_id),
        'expense': entry_rows(Transaction, 'expense', Transaction.category, user_id),
        'transfer': transfer_rows(user_id),
    }
    if kind == 'expense':
        selected = sources['expense'].where(Transaction.refund_of.is_(None))
    elif kind == 'refund':
        selected = sources['expense'].where(Transaction.refund_of.isnot(None))
    elif kind == 'income':
        selected = sources['income']
    elif kind == 'transfer':
        selected = sources['transfer']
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
    page_rows = db.session.execute(
        query.order_by(rows.c.date.desc(), rows.c.type, rows.c.id.desc())
        .offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE + 1)
    ).mappings().all()
    return jsonify(items=[dict(row, date=row.date.isoformat()) for row in page_rows[:PAGE_SIZE]],
                   hasMore=len(page_rows) > PAGE_SIZE)
