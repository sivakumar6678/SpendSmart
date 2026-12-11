from datetime import date

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from extensions import db
from models import Account, AccountTransfer, Income, Transaction
from money import finite_amount, positive_amount

accounts_bp = Blueprint('accounts', __name__)


def owned_account_id(user_id, value):
    if value in (None, ''):
        return None
    if type(value) is not int or Account.query.filter_by(id=value, user_id=user_id).first() is None:
        raise ValueError('Choose an account you own')
    return value


def sums(model, account_column, user_id, as_of):
    return dict(db.session.query(account_column, db.func.sum(model.amount)).filter(
        model.user_id == user_id, model.date <= as_of
    ).group_by(account_column).all())


@accounts_bp.get('/accounts')
@jwt_required()
def list_accounts():
    user_id = get_jwt_identity()
    today = date.today()
    income = sums(Income, Income.account_id, user_id, today)
    expense = sums(Transaction, Transaction.account_id, user_id, today)
    incoming = sums(AccountTransfer, AccountTransfer.to_account_id, user_id, today)
    outgoing = sums(AccountTransfer, AccountTransfer.from_account_id, user_id, today)
    accounts = [{
        'id': item.id, 'name': item.name, 'kind': item.kind, 'openingBalance': item.opening_balance,
        'balance': item.opening_balance + income.get(item.id, 0) - expense.get(item.id, 0)
        + incoming.get(item.id, 0) - outgoing.get(item.id, 0),
    } for item in Account.query.filter_by(user_id=user_id).order_by(Account.id)]
    transfers = [{
        'id': item.id, 'fromAccountId': item.from_account_id, 'toAccountId': item.to_account_id,
        'amount': item.amount, 'date': item.date.isoformat(),
    } for item in AccountTransfer.query.filter_by(user_id=user_id)
        .order_by(AccountTransfer.date.desc(), AccountTransfer.id.desc()).limit(30)]
    return jsonify(
        accounts=accounts, transfers=transfers,
        availableBalance=sum(item['balance'] for item in accounts if item['kind'] != 'savings'),
        fullBalance=sum(item['balance'] for item in accounts),
        unassignedBalance=income.get(None, 0) - expense.get(None, 0),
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
