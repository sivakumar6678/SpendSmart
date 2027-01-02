from flask import Blueprint, jsonify, request, current_app
from flask_jwt_extended import create_access_token, jwt_required, get_jwt_identity, get_jwt, set_access_cookies, unset_jwt_cookies
from pathlib import Path
from PIL import Image, UnidentifiedImageError
import warnings
import re
from sqlalchemy.exc import IntegrityError
from uuid import uuid4
from secrets import token_urlsafe
from recovery import send_recovery_code
from accounts import (INTEREST_LABEL, LOAN_METHOD, Loan, LoanRepayment,
                      PocketCapacityError, assert_pocket_capacity,
                      owned_account_id)
from entry_changes import record_change, snapshot
from allocations import approved_allocation_for
from decimal import Decimal
from money import ZERO_MONEY, finite_amount, positive_amount, nonnegative_amount
from datetime import date, datetime, timedelta
from collections import defaultdict
from hashlib import sha256
import os
from extensions import db, jwt
from models import (Account, RevokedSession, SavingsPocket, User, Transaction, Income, Budget,
                    SavingGoal, Notification, Achievement, PasswordResetToken)

api_bp = Blueprint('api', __name__)

@jwt.token_in_blocklist_loader
def session_revoked(_header, payload):
    return db.session.get(RevokedSession, payload['jti']) is not None


@api_bp.post('/logout')
@jwt_required()
def logout():
    token = get_jwt()
    db.session.merge(RevokedSession(jti=token['jti'], expires_at=token['exp']))
    db.session.commit()
    response = jsonify(message='Signed out')
    unset_jwt_cookies(response)
    return response, 200


@api_bp.get('/session')
@jwt_required()
def session_status():
    return jsonify(authenticated=True, userId=str(get_jwt_identity()), sessionId=get_jwt()['jti']), 200


@api_bp.post('/pin/reauth')
@jwt_required()
def reauthenticate_for_pin_reset():
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error='Email and password are required'), 400
    email = data.get('email')
    password = data.get('password')
    if not isinstance(email, str) or not isinstance(password, str):
        return jsonify(error='Email and password are required'), 400

    user = db.session.get(User, get_jwt_identity())
    if user is None or email.strip().lower() != user.email.lower() or not user.check_password(password):
        return jsonify(error='Email or password is incorrect'), 401
    return jsonify(authenticated=True), 200


def password_version(user):
    return sha256(user.password_hash.encode()).hexdigest()


@jwt.token_verification_loader
def verify_password_version(_header, payload):
    user = db.session.get(User, payload.get('sub'))
    return user is not None and payload.get('password_version') == password_version(user)


def valid_password(value):
    return isinstance(value, str) and 1 <= len(value.encode('utf-8')) <= 72


def month_bounds(column, month, year):
    start = date(year, month, 1)
    end = date(year + (month == 12), month % 12 + 1, 1)
    return column >= start, column < end


def _entry_query(model, user_id):
    """Apply the same filters before counting and paging both list APIs."""
    from models import IncomeTag, TransactionTag, Tag
    args = request.args
    query = model.query.filter_by(user_id=user_id)
    if args.get('accountId'):
        account_id = owned_account_id(user_id, int(args['accountId']))
        query = query.filter(model.account_id == account_id)
    if args.get('q'):
        term = args['q'].strip().lower()
        if len(term) > 100:
            raise ValueError('Search up to 100 characters')
        label = model.source if model is Income else model.category
        query = query.filter(db.or_(*(db.func.lower(column).contains(term, autoescape=True)
                                     for column in (label, model.notes, model.payment_method))))
    if args.get('month'):
        month = int(args['month'])
        if not 1 <= month <= 12:
            raise ValueError('Invalid month')
        query = query.filter(db.extract('month', model.date) == month)
    start = date.fromisoformat(args['start_date']) if args.get('start_date') else None
    end = date.fromisoformat(args['end_date']) if args.get('end_date') else None
    low = finite_amount(args['min_amount']) if args.get('min_amount') else None
    high = finite_amount(args['max_amount']) if args.get('max_amount') else None
    if (start and end and start > end) or (low is not None and high is not None and low > high):
        raise ValueError('Invalid filter range')
    if start:
        query = query.filter(model.date >= start)
    if end:
        query = query.filter(model.date <= end)
    if low is not None:
        query = query.filter(model.amount >= low)
    if high is not None:
        query = query.filter(model.amount <= high)
    label = 'source' if model is Income else 'category'
    if args.get(label):
        query = query.filter(getattr(model, label) == args[label].strip())
    if args.get('payment_method'):
        query = query.filter(model.payment_method == args['payment_method'])
    if args.get('subcategory'):
        query = query.filter(model.subcategory_id == int(args['subcategory']))
    if args.get('tag'):
        link, key = ((IncomeTag, IncomeTag.income_id) if model is Income
                     else (TransactionTag, TransactionTag.transaction_id))
        query = (query.join(link, key == model.id).join(Tag, Tag.id == link.tag_id)
                 .filter(Tag.user_id == user_id, db.func.lower(Tag.name) == args['tag'].strip().lower()))
    return query


def apply_pagination(query, default_limit=200):
    """AUDIT-R3: legacy lists are bounded by default (200) instead of
    unbounded; ?limit=1..500&offset= overrides explicitly."""
    limit = request.args.get('limit')
    offset = request.args.get('offset')
    try:
        page_size = int(limit) if limit is not None else default_limit
        start = int(offset) if offset is not None else 0
        if not 1 <= page_size <= 500 or not 0 <= start <= 10_000_000:
            raise ValueError
    except ValueError as error:
        raise ValueError("Use a limit between 1 and 500 and a valid offset") from error
    return query.limit(page_size).offset(start)


def valid_budget_period(month, year):
    if type(month) is not int or type(year) is not int or not 1 <= month <= 12 or not 1 <= year <= 9998:
        raise ValueError("Invalid budget period")


def expense_amount():
    """Signed expense amount (Checkpoint 2.3): refunds (refund_of set)
    count negative so spending totals net off; ordinary expenses positive.
    Use for every SUM over Transaction.amount so refunds never inflate
    spending and never masquerade as income."""
    from sqlalchemy import case
    return case((Transaction.refund_of.isnot(None), -Transaction.amount),
                else_=Transaction.amount)


# ---------------------------------------------------------------------------
# AUDIT-R1 (user decision 2026-12-12): loan interest reporting.
#
# Interest is DERIVED from loan_repayments — no ledger rows are written:
#   borrowed repayment interest -> expense, category 'Interest'
#   lent repayment interest     -> income,  source  'Interest'
#   payment method              -> 'Loan' for both
# Principal never becomes income or expense. Every income/expense
# aggregate (user-data, overview, budgets, analytics, history, the
# frontend CSV built from overview) folds these two derived sums in
# exactly once, so category/source/payment-method breakdowns always
# reconcile with their totals. Interest is attributed to the repayment
# date (cash basis).
# ---------------------------------------------------------------------------

def _interest_join(user_id):
    return LoanRepayment.__table__.join(
        Loan.__table__, Loan.id == LoanRepayment.loan_id)


def loan_interest_expense(user_id, filters=()):
    """Paid (borrowed-direction) interest for the user's loans, as an
    expense-side derived sum. Builds a fresh filtered query per call."""
    from sqlalchemy import select
    return (select(db.func.coalesce(db.func.sum(LoanRepayment.interest_amount), ZERO_MONEY))
            .select_from(_interest_join(user_id))
            .where(LoanRepayment.user_id == user_id,
                   Loan.direction == 'borrowed', *filters))


def loan_interest_income(user_id, filters=()):
    """Received (lent-direction) interest for the user's loans, as an
    income-side derived sum. Builds a fresh filtered query per call."""
    from sqlalchemy import select
    return (select(db.func.coalesce(db.func.sum(LoanRepayment.interest_amount), ZERO_MONEY))
            .select_from(_interest_join(user_id))
            .where(LoanRepayment.user_id == user_id,
                   Loan.direction == 'lent', *filters))


def loan_interest_in_window(user_id, column, start=None, end=None):
    """(paid, received) derived interest within [start, end) — either
    bound may be None for an open side."""
    return (loan_interest_expense(user_id, date_range_filters(column, start, end)),
            loan_interest_income(user_id, date_range_filters(column, start, end)))


def date_range_filters(column, start, end):
    filters = []
    if start is not None:
        filters.append(column >= start)
    if end is not None:
        filters.append(column < end)
    return tuple(filters)


def _scalar_sum(query):
    return db.session.execute(query).scalar_one()


def _idempotency_key_from(data):
    """Phase 6: optional client key (body field or header) for offline
    queued creates. Returns a validated key string or None."""
    if isinstance(data, dict) and 'expectedUserId' in data:
        if str(data['expectedUserId']) != str(get_jwt_identity()):
            raise ValueError('Offline entry belongs to another account; sign in to its owner')
    raw = data.get('idempotencyKey') if isinstance(data, dict) else None
    if not raw:
        raw = request.headers.get('Idempotency-Key')
    if raw is None or raw == '':
        return None
    if not isinstance(raw, str) or not 1 <= len(raw.strip()) <= 80:
        raise ValueError('Invalid idempotency key')
    return raw.strip()


def _idempotent_replay(user_id, key, kind):
    """Returns (entry_id, kind) when this key already completed, else
    None. Caller holds the user-row lock."""
    from models import IdempotencyKey
    row = IdempotencyKey.query.filter_by(user_id=user_id, key=key).first()
    if row is None:
        return None
    if row.entry_kind != kind:
        raise ValueError('Idempotency key was used for a different entry type')
    return row.entry_id


def _record_idempotency(user_id, key, endpoint, kind, entry_id):
    if not key:
        return
    from models import IdempotencyKey
    db.session.add(IdempotencyKey(user_id=user_id, key=key, endpoint=endpoint,
                                  entry_kind=kind, entry_id=entry_id))
    db.session.flush()


def add_derived_interest(amount, paid, received, kind, label=None):
    """Fold derived interest into a breakdown amount."""
    if kind == 'expense':
        add = paid if label in (None, INTEREST_LABEL, LOAN_METHOD) else ZERO_MONEY
    else:
        add = received if label in (None, INTEREST_LABEL, LOAN_METHOD) else ZERO_MONEY
    return (amount or ZERO_MONEY) + add


# Login end point
@api_bp.route('/login', methods=['POST'])
def login():
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error="Expected a JSON object"), 400
    email = data.get("email")
    password = data.get("password")
    if not isinstance(email, str) or not valid_password(password):
        return jsonify(error="Enter a valid email and password"), 400
    user = User.query.filter_by(email=email).first()

    if user and user.check_password(password):
        access_token = create_access_token(identity=str(user.id), additional_claims={'password_version': password_version(user)})
        # Phase 6: record this login session for list/revoke support.
        try:
            from ecosystem import record_login_session
            from models import Category
            from taxonomy import ensure_seeded
            User.query.filter_by(id=user.id).with_for_update().one()
            if not Category.query.filter_by(user_id=user.id).with_for_update().first():
                ensure_seeded(user.id)
            record_login_session(user.id, access_token)
            db.session.commit()
        except Exception:
            db.session.rollback()
            return jsonify(error='Could not start a session. Please try again.'), 503
        response = jsonify(message="Login successful")
        set_access_cookies(response, access_token)
        return response, 200
    return jsonify({"error": "Invalid email or password"}), 401


@api_bp.route('/signup', methods=['POST'])
def signup():
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error="Expected a JSON object"), 400
    if not data:
        return jsonify({"error": "No data provided"}), 400

    username = data.get("username")
    full_name = data.get("fullName")
    email = data.get("email")
    password = data.get("password")

    # Validate required fields
    if not (isinstance(username, str) and 1 <= len(username.strip()) <= 50
            and isinstance(full_name, str) and 1 <= len(full_name.strip()) <= 100
            and isinstance(email, str) and 3 <= len(email) <= 120 and "@" in email
            and valid_password(password)):
        return jsonify({"error": "All fields are required"}), 400

    # Check if username or email already exists
    existing_user = User.query.filter((User.username == username) | (User.email == email)).first()
    if existing_user:
        return jsonify({"error": "Username or email already exists"}), 400

    # Attempt to create the user
    try:
        new_user = User(username=username, full_name=full_name, email=email)
        new_user.set_password(password)
        db.session.add(new_user)
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Signup failed")
        return jsonify(error="Could not create the account"), 500

    return jsonify({"message": "Signup successful"}), 201


def recovery_digest(code):
    # Fit the existing indexed token column while retaining 144 bits.
    return sha256(code.encode()).hexdigest()[:36]


@api_bp.post('/password-recovery')
def request_password_recovery():
    if not current_app.config['SMTP_HOST'] or not current_app.config['SMTP_FROM']:
        return jsonify(error='Email recovery is unavailable on this server'), 503

    data = request.get_json()
    if not isinstance(data, dict) or not isinstance(data.get('email'), str):
        return jsonify(error='Enter a valid email address'), 400

    user = User.query.filter_by(email=data['email']).first()
    if user:
        code = token_urlsafe(27)
        token = PasswordResetToken(user_id=user.id, token=recovery_digest(code))
        db.session.add(token)
        db.session.commit()
        try:
            send_recovery_code(user.email, code)
        except (OSError, ValueError):
            db.session.delete(token)
            db.session.commit()
            current_app.logger.warning('Recovery email delivery failed')
    return jsonify(message='If the account exists, a recovery code will be sent'), 202


@api_bp.route('/reset-password', methods=['POST'])
def reset_password():
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error="Expected a JSON object"), 400
    email = data.get("email")
    current_password = data.get("password")
    code = data.get("recoveryCode")
    new_password = data.get("newPassword")
    confirm_new_password = data.get("confirmNewPassword")

    if not all(isinstance(value, str) and value for value in (email, new_password, confirm_new_password)):
        return jsonify({"error": "All fields are required"}), 400

    if not valid_password(new_password):
        return jsonify(error="Passwords must be 1 to 72 bytes"), 400

    if new_password != confirm_new_password:
        return jsonify({"error": "Passwords do not match"}), 400

    if code is None and not valid_password(current_password):
        return jsonify(error='Enter the current password or a recovery code'), 400
    if code is not None and (not isinstance(code, str) or len(code) != 36):
        return jsonify(error='Invalid or expired recovery code'), 400

    user = User.query.filter_by(email=email).with_for_update().first()
    if code is None:
        if not user or not user.check_password(current_password):
            return jsonify(error='Invalid email or current password'), 401
    else:
        if not user:
            return jsonify(error='Invalid or expired recovery code'), 400
        token = PasswordResetToken.query.filter_by(user_id=user.id, token=recovery_digest(code)).with_for_update().first()
        if token is None or not token.is_valid():
            return jsonify(error='Invalid or expired recovery code'), 400

    try:
        user.set_password(new_password)
        PasswordResetToken.query.filter_by(user_id=user.id).delete()
        # Phase 6: password change invalidates every recorded session
        # (the password_version claim already kills the tokens).
        from ecosystem import revoke_all_sessions
        revoke_all_sessions(user.id)
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Password change failed")
        return jsonify({"error": "An error occurred while changing the password"}), 500

    response = jsonify(message="Password reset successful")
    unset_jwt_cookies(response)
    return response, 200


@api_bp.route('/user-data', methods=['GET'])
@jwt_required()
def get_user_data():
    user_id = get_jwt_identity()  # Retrieve the user ID from the JWT token

    # Fetch the user from the database
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({"error": "User not found"}), 404

    # Get the current month and year
    current_month = datetime.now().month
    current_year = datetime.now().year

    # Calculate all-time income and expenses for accurate balance.
    # AUDIT-R1: loan interest is derived in exactly once each way;
    # principal (receipts and repayments) never enters income/expense.
    paid_all, received_all = loan_interest_in_window(user.id, LoanRepayment.date)
    total_income = (db.session.query(db.func.sum(Income.amount)).filter(
        Income.user_id == user.id
    ).scalar() or ZERO_MONEY) + _scalar_sum(received_all)

    total_expenses = (db.session.query(db.func.sum(expense_amount())).filter(
        Transaction.user_id == user.id
    ).scalar() or ZERO_MONEY) + _scalar_sum(paid_all)

    # Also calculate monthly for reference
    month_start = date(current_year, current_month, 1)
    month_end = date(current_year + (current_month == 12), current_month % 12 + 1, 1)
    paid_month, received_month = loan_interest_in_window(
        user.id, LoanRepayment.date, month_start, month_end)
    total_monthly_income = (db.session.query(db.func.sum(Income.amount)).filter(
        Income.user_id == user.id,
        *month_bounds(Income.date, current_month, current_year)
    ).scalar() or ZERO_MONEY) + _scalar_sum(received_month)

    total_monthly_expenses = (db.session.query(db.func.sum(expense_amount())).filter(
        Transaction.user_id == user.id,
        *month_bounds(Transaction.date, current_month, current_year)
    ).scalar() or ZERO_MONEY) + _scalar_sum(paid_month)

    # Get the recent transactions (last 5)
    recent_transactions = [
        {"category": transaction.category, "amount": transaction.amount}
        for transaction in user.transactions.order_by(Transaction.date.desc()).limit(5).all()
    ]

    # Prepare the response data
    user_data = {
        "fullName": user.full_name,
        "email": user.email,
        "gender": user.gender,
        "profilePic": user.profile_pic,
        "qualifications": user.qualifications,
        "accountBalance": total_income - total_expenses,
        "totalIncome": total_income,
        "totalExpenses": total_expenses,
        "createdAt": user.created_at,
        "recentTransactions": recent_transactions,
        "totalMonthlyIncome": total_monthly_income,
        "totalMonthlyExpenses": total_monthly_expenses
    }

    return jsonify(user_data)
    
@api_bp.route('/update-profile', methods=['POST'])
@jwt_required()
def update_profile():
    user_id = get_jwt_identity()  # Get user ID from JWT token

    # Fetch the user from the database
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({"error": "User not found"}), 404

    full_name = request.form.get('fullName', user.full_name).strip()
    email = request.form.get('email', user.email).strip()
    gender = request.form.get('gender', user.gender or '').strip()
    if not 1 <= len(full_name) <= 100 or len(email) > 120 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email) or len(gender) > 10:
        return jsonify(error='Enter a valid name, email and gender'), 400
    if User.query.filter(User.email == email, User.id != user.id).first():
        return jsonify(error='That email is already in use'), 409
    user.full_name, user.email, user.gender = full_name, email, gender

    upload_path = None
    try:
        file = request.files.get('profileImage')
        if file:
            suffix = Path(file.filename).suffix.lower()
            if suffix not in {'.jpg', '.jpeg', '.png', '.gif', '.webp'}:
                return jsonify({"error": "Choose a JPEG, PNG, GIF, or WebP image"}), 400
            upload_dir = Path(current_app.root_path) / current_app.config['UPLOAD_FOLDER']
            upload_dir.mkdir(parents=True, exist_ok=True)
            upload_path = upload_dir / f'{uuid4().hex}{suffix}'
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter('error', Image.DecompressionBombWarning)
                    with Image.open(file.stream) as image:
                        if image.format not in {'JPEG', 'PNG', 'GIF', 'WEBP'} or image.width * image.height > 16_000_000:
                            raise ValueError('Image dimensions or format are unsupported')
                        image.load()
                        upload_path = upload_path.with_suffix('.png')
                        image.convert('RGBA').save(upload_path, format='PNG')
            except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombWarning, Image.DecompressionBombError):
                db.session.rollback()
                upload_path.unlink(missing_ok=True)
                return jsonify(error='Choose a valid image with at most 16 million pixels'), 400
            user.profile_pic = upload_path.relative_to(current_app.root_path).as_posix()
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        if upload_path:
            upload_path.unlink(missing_ok=True)
        return jsonify(error='That email is already in use'), 409
    except Exception:
        db.session.rollback()
        if upload_path:
            upload_path.unlink(missing_ok=True)
        current_app.logger.exception("Profile update failed")
        return jsonify({"error": "An error occurred while updating the profile"}), 500

    # Return the updated user data
    return jsonify({
        "id": user.id,
        "fullName": user.full_name,
        "email": user.email,
        "gender": user.gender,
        "profilePic": user.profile_pic,  # Note: Match frontend field names
        "createdAt": user.created_at
    }), 200


@api_bp.route('/add-income', methods=['POST'])
@jwt_required()  # Protect this route with JWT
def add_income():
    user_id = get_jwt_identity()  # Get user ID from JWT token

    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error="Expected a JSON object"), 400

    # Validate the input
    if not data.get('source') or not data.get('amount') or not data.get('date'):
        return jsonify({'error': 'Missing required fields'}), 400

    try:
        amount = positive_amount(data['amount'])
        date_received = datetime.strptime(data['date'], '%Y-%m-%d').date()
        account_id = owned_account_id(user_id, data.get('accountId'))

        # Create a new income entry and associate it with the user_id
        # Checkpoint 2.2: trim-normalize labels so aggregates don't fragment.
        income_entry = Income(
            account_id=account_id,
            user_id=user_id,  # Use the user_id from the JWT token
            source=data['source'].strip(),
            amount=amount,
            date=date_received,
            payment_method=data.get('paymentMethod', 'Bank Transfer'),
            notes=data.get('notes', ''),
            other_source=data.get('otherSource', '')
        )

        # Add the income entry to the database and commit the transaction.
        # AUDIT-R1: standard lock order (user row first) so balance
        # mutations serialize with pocket/allocation writers; creation
        # only raises balances, so no capacity check is needed.
        User.query.filter_by(id=user_id).with_for_update().first()
        # Phase 6: offline replay — same key returns the original entry.
        idem_key = _idempotency_key_from(data)
        if idem_key:
            replay_id = _idempotent_replay(user_id, idem_key, 'income')
            if replay_id is not None:
                db.session.rollback()
                return jsonify({'message': 'Income added successfully!',
                                'data': {'id': replay_id}, 'idempotentReplay': True}), 200
        # Phase 2.2: resolve subcategory + tags under the lock.
        from taxonomy import parse_tag_names, resolve_subcategory, sync_entry_tags
        from models import IncomeTag
        sub_id, _sub_name = resolve_subcategory(
            user_id, 'income', income_entry.source,
            data.get('subcategoryId'), data.get('subcategory'))
        income_entry.subcategory_id = sub_id
        tag_names = parse_tag_names(data.get('tags'))
        db.session.add(income_entry)
        db.session.flush()
        sync_entry_tags(user_id, Income, IncomeTag, income_entry.id, tag_names)
        record_change(user_id, 'income', income_entry.id, 'create', None,
                      snapshot(income_entry, 'income'))
        _record_idempotency(user_id, idem_key, 'add_income', 'income', income_entry.id)
        db.session.commit()
        data = {**data, 'id': income_entry.id}

        # Return success response with the added income data
        return jsonify({'message': 'Income added successfully!', 'data': data}), 200

    except (ValueError, TypeError):
        db.session.rollback()
        return jsonify({'error': 'Enter a positive amount and a valid date'}), 400
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Failed to save entry")
        return jsonify({'error': 'Could not save entry'}), 500

# Endpoint to get the user's income data (total income and recent income)
@api_bp.route('/get-user-income', methods=['GET'])
@jwt_required()
def get_user_income():
    user_id = get_jwt_identity()  # Retrieve the user ID from the JWT token

    try:
        # Calculate total monthly income (AUDIT-R1: derived loan interest
        # received counts once as income; principal never does)
        today = datetime.now().date()
        first_day_of_month = today.replace(day=1)
        next_month = date(today.year + (today.month == 12), today.month % 12 + 1, 1)

        _, received_month = loan_interest_in_window(
            user_id, LoanRepayment.date, first_day_of_month, next_month)
        total_income = (db.session.query(db.func.sum(Income.amount)).filter(
            Income.user_id == user_id,
            Income.date >= first_day_of_month, Income.date < next_month
        ).scalar() or ZERO_MONEY) + _scalar_sum(received_month)

        # Calculate all-time total income
        _, received_all = loan_interest_in_window(user_id, LoanRepayment.date)
        all_time_income = (db.session.query(db.func.sum(Income.amount)).filter(
            Income.user_id == user_id
        ).scalar() or ZERO_MONEY) + _scalar_sum(received_all)

        # Get income entries (AUDIT-R3: bounded by default via
        # apply_pagination; ?limit=&offset= override).
        try:
            income_query = _entry_query(Income, user_id)
            total_entries, matched_amount = income_query.with_entities(
                db.func.count(), db.func.sum(Income.amount)).one()
            recent_income = apply_pagination(income_query.order_by(Income.date.desc(), Income.id.desc())).all()
            limit = int(request.args.get('limit', 200))
            offset = int(request.args.get('offset', 0))
        except ValueError as error:
            return jsonify(error=str(error)), 400

        # Prepare the response data (Phase 2.2: subcategory + tags).
        from taxonomy import tags_map
        income_tag_map = tags_map(user_id, Income, [i.id for i in recent_income])
        recent_income_data = [{
            'id': income.id,
            'accountId': income.account_id,
            'source': income.source,
            'subcategoryId': income.subcategory_id,
            'tags': income_tag_map.get(income.id, []),
            'amount': income.amount,
            'date': income.date.strftime('%Y-%m-%d'),
            'paymentMethod': income.payment_method,
            'notes': income.notes,
            'otherSource': income.other_source
        } for income in recent_income]

        return jsonify({
            'totalMonthlyIncome': total_income,
            'totalIncome': all_time_income,
            'recentIncome': recent_income_data,
            'matchedAmount': matched_amount or ZERO_MONEY,
            'pagination': {'total': total_entries, 'limit': limit, 'offset': offset,
                           'hasMore': offset + len(recent_income) < total_entries}
        }), 200
    except Exception:
        current_app.logger.exception('Database read failed')
        return jsonify(error='Could not load the requested data'), 500

@api_bp.route('/add-expense', methods=['POST'])
@jwt_required()  # Protect this route with JWT
def add_expense():
    user_id = get_jwt_identity()  # Extract user ID from the JWT token

    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error="Expected a JSON object"), 400

    # Validate the input
    if not data.get('category') or not data.get('amount') or not data.get('date') or not data.get('paymentMethod'):
        return jsonify({'error': 'Missing required fields'}), 400

    try:
        amount = positive_amount(data['amount'])
        date_spent = datetime.strptime(data['date'], '%Y-%m-%d').date()

        User.query.filter_by(id=user_id).with_for_update().first()
        # Create a new expense entry associated with the authenticated user
        # Checkpoint 2.2: trim-normalize labels so aggregates don't fragment.
        expense_entry = Transaction(
            account_id=owned_account_id(user_id, data.get('accountId')),
            user_id=user_id,  # Use the user_id from the JWT token
            category=data['category'].strip(),
            amount=amount,
            date=date_spent,
            payment_method=data['paymentMethod'],
            notes=data.get('notes', ''),
            other_source=data.get('otherSource', '')
        )

        # Phase 6: offline replay — same key returns the original entry.
        idem_key = _idempotency_key_from(data)
        if idem_key:
            replay_id = _idempotent_replay(user_id, idem_key, 'expense')
            if replay_id is not None:
                db.session.rollback()
                return jsonify({'message': 'Expense added successfully!',
                                'data': {'id': replay_id}, 'idempotentReplay': True}), 200
        if data.get('cardId') is not None:
            from models import CreditCard
            from accounts import _card_totals
            if expense_entry.account_id is not None or type(data['cardId']) is not int:
                return jsonify(error='Choose either a card or an account'), 400
            card = CreditCard.query.filter_by(user_id=user_id, id=data['cardId']).first()
            if not card:
                return jsonify(error='Unknown card'), 404
            charged, paid = _card_totals(user_id, card)
            if charged - paid + amount > card.credit_limit:
                return jsonify(error='Purchase exceeds available credit'), 400
            expense_entry.card_id = card.id
            expense_entry.payment_method = 'Pay Later' if card.pay_later else 'Credit Card'
        elif data.get('paymentMethod') in ('Credit Card', 'Pay Later'):
            return jsonify(error='Choose the card funding this purchase'), 400
        from taxonomy import parse_tag_names, resolve_subcategory, sync_entry_tags
        from models import TransactionTag
        sub_id, _sub_name = resolve_subcategory(
            user_id, 'expense', expense_entry.category,
            data.get('subcategoryId'), data.get('subcategory'))
        expense_entry.subcategory_id = sub_id
        tag_names = parse_tag_names(data.get('tags'))
        db.session.add(expense_entry)
        db.session.flush()
        if expense_entry.card_id:
            from accounts import assert_card_capacity
            assert_card_capacity(user_id, expense_entry.card_id, date_spent)
        sync_entry_tags(user_id, Transaction, TransactionTag, expense_entry.id, tag_names)
        record_change(user_id, 'expense', expense_entry.id, 'create', None,
                      snapshot(expense_entry, 'expense'))
        _record_idempotency(user_id, idem_key, 'add_expense', 'expense', expense_entry.id)
        assert_pocket_capacity(user_id, expense_entry.account_id, date_spent)
        db.session.commit()
        data = {**data, 'id': expense_entry.id}

        # Return success response with the added expense data
        return jsonify({'message': 'Expense added successfully!', 'data': data}), 200

    except PocketCapacityError as error:
        db.session.rollback()
        return jsonify({'error': str(error)}), 409
    except (ValueError, TypeError):
        db.session.rollback()
        return jsonify({'error': 'Enter a positive amount and a valid date'}), 400
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Failed to save entry")
        return jsonify({'error': 'Could not save entry'}), 500

# Endpoint to get the user's expense data (total expenses and recent expenses)
@api_bp.route('/get-user-expenses', methods=['GET'])
@jwt_required()
def get_user_expenses():
    user_id = get_jwt_identity()  # Retrieve the user ID from the JWT token

    try:
        # Calculate total monthly expenses (AUDIT-R1: derived loan
        # interest paid counts once as an expense; principal never does)
        today = datetime.now().date()
        first_day_of_month = today.replace(day=1)
        next_month = date(today.year + (today.month == 12), today.month % 12 + 1, 1)

        paid_month, _ = loan_interest_in_window(
            user_id, LoanRepayment.date, first_day_of_month, next_month)
        total_expenses = (db.session.query(db.func.sum(expense_amount())).filter(
            Transaction.user_id == user_id,
            Transaction.date >= first_day_of_month, Transaction.date < next_month
        ).scalar() or ZERO_MONEY) + _scalar_sum(paid_month)

        # Calculate all-time total expenses
        paid_all, _ = loan_interest_in_window(user_id, LoanRepayment.date)
        all_time_expenses = (db.session.query(db.func.sum(expense_amount())).filter(
            Transaction.user_id == user_id
        ).scalar() or ZERO_MONEY) + _scalar_sum(paid_all)

        # Get expense entries (AUDIT-R3: bounded by default).
        try:
            expense_query = _entry_query(Transaction, user_id)
            total_entries, matched_amount = expense_query.with_entities(
                db.func.count(), db.func.sum(expense_amount())).one()
            recent_expenses = apply_pagination(expense_query.order_by(Transaction.date.desc(), Transaction.id.desc())).all()
            limit = int(request.args.get('limit', 200))
            offset = int(request.args.get('offset', 0))
        except ValueError as error:
            return jsonify(error=str(error)), 400

        # Prepare the response data (Phase 2.2: subcategory + tags).
        from taxonomy import tags_map
        expense_tag_map = tags_map(user_id, Transaction, [e.id for e in recent_expenses])
        recent_expense_data = [{
            'id': expense.id,
            'accountId': expense.account_id,
            'category': expense.category,
            'subcategoryId': expense.subcategory_id,
            'tags': expense_tag_map.get(expense.id, []),
            'amount': expense.amount,
            'refundOf': expense.refund_of, 'cardId': expense.card_id,
            'paymentMethod': expense.payment_method,
            'notes': expense.notes,
            'otherSource': expense.other_source,
            'date': expense.date.strftime('%Y-%m-%d')
        } for expense in recent_expenses]

        return jsonify({
            'totalMonthlyExpenses': total_expenses,
            'totalExpenses': all_time_expenses,
            'recentExpenses': recent_expense_data,
            'matchedAmount': matched_amount or ZERO_MONEY,
            'pagination': {'total': total_entries, 'limit': limit, 'offset': offset,
                           'hasMore': offset + len(recent_expenses) < total_entries}
        }), 200
    except Exception:
        current_app.logger.exception('Database read failed')
        return jsonify(error='Could not load the requested data'), 500


# =============================================
# BUDGET ROUTES
# =============================================

def create_notification(user_id, message, notification_type='info', dedupe_key=None):
    """Helper to create a notification.

    Checkpoint 1C.2: when dedupe_key is given the notification is a
    singleton per (user, key) — an existing row wins and nothing is added.
    A nested savepoint makes concurrent inserts safe: a lost race rolls
    back only the duplicate, never the caller's transaction.
    Returns True if a new notification was added.
    """
    if dedupe_key is not None:
        existing = Notification.query.filter_by(
            user_id=user_id, dedupe_key=dedupe_key).first()
        if existing is not None:
            return False
    notification = Notification(
        user_id=user_id,
        message=message,
        type=notification_type,
        dedupe_key=dedupe_key,
    )
    if dedupe_key is None:
        db.session.add(notification)
        return True
    try:
        with db.session.begin_nested():
            db.session.add(notification)
            db.session.flush()
    except IntegrityError:
        db.session.expunge(notification)
        return False
    return True


BUDGET_KINDS = ('monthly', 'weekly', 'daily', 'custom', 'salary', 'event')


def _budget_window(budget):
    """(start_inclusive, end_exclusive) for a budget row. Monthly rows
    created before Phase 3 may lack period columns — derive from
    month/year then (defensive; the migration backfills)."""
    if budget.period_start is not None and budget.period_end is not None:
        return budget.period_start, budget.period_end
    start = date(budget.year, budget.month, 1)
    end = date(budget.year + (budget.month == 12), budget.month % 12 + 1, 1)
    return start, end


def _resolve_budget_window(data, existing=None):
    """Resolve (kind, start, end, month, year, salary_day, event_label)
    from a create/update payload. Monthly derives from month/year as
    before (backward compatible); other kinds take explicit dates."""
    kind = data.get('periodKind', existing.period_kind if existing else 'monthly')
    if kind not in BUDGET_KINDS:
        raise ValueError('Choose a valid budget period type')
    if kind == 'monthly':
        month = data.get('month', existing.month if existing else datetime.now().month)
        year = data.get('year', existing.year if existing else datetime.now().year)
        valid_budget_period(month, year)
        start = date(year, month, 1)
        end = date(year + (month == 12), month % 12 + 1, 1)
        return kind, start, end, month, year, None, None
    # Non-monthly: explicit window (week anchor / salary day derived).
    salary_day = data.get('salaryDay', existing.salary_day if existing else None)
    if kind == 'salary':
        if salary_day is None:
            salary_day = data.get('salary_day', 1)
        if type(salary_day) is not int or not 1 <= salary_day <= 28:
            raise ValueError('Salary day must be between 1 and 28')
    raw = data.get('periodStart') or data.get('startDate') or (
        existing.period_start.isoformat() if existing and existing.period_start else None)
    raw_end = data.get('periodEnd') or data.get('endDate') or (
        existing.period_end.isoformat() if existing and existing.period_end else None)
    if kind == 'weekly':
        anchor = datetime.strptime(raw, '%Y-%m-%d').date() if raw else datetime.now().date()
        start = anchor - timedelta(days=anchor.weekday())  # Monday
        end = start + timedelta(days=7)
    elif kind == 'daily':
        start = datetime.strptime(raw, '%Y-%m-%d').date() if raw else datetime.now().date()
        end = start + timedelta(days=1)
    elif kind == 'salary':
        anchor = datetime.strptime(raw, '%Y-%m-%d').date() if raw else datetime.now().date()
        start = date(anchor.year, anchor.month, salary_day)
        if anchor < start:
            # Cycle containing anchor starts the previous month.
            if anchor.month == 1:
                start = date(anchor.year - 1, 12, salary_day)
            else:
                start = date(anchor.year, anchor.month - 1, salary_day)
        end = date(start.year + (start.month == 12), start.month % 12 + 1, salary_day)
    else:  # custom | event
        if not raw or not raw_end:
            raise ValueError('Custom and event budgets need start and end dates')
        start = datetime.strptime(raw, '%Y-%m-%d').date()
        end_inclusive = datetime.strptime(raw_end, '%Y-%m-%d').date()
        if end_inclusive < start:
            raise ValueError('End date must not be before start date')
        if (end_inclusive - start).days > 366 * 5:
            raise ValueError('Budget period is too long (maximum 5 years)')
        end = end_inclusive + timedelta(days=1)
    event_label = data.get('eventLabel', existing.event_label if existing else None)
    if kind == 'event' and (not isinstance(event_label, str) or not event_label.strip()):
        raise ValueError('Enter an event name')
    if isinstance(event_label, str):
        event_label = event_label.strip() or None
    return kind, start, end, start.month, start.year, salary_day, event_label


def _next_budget_window(budget):
    """Next same-scope window for rollover, or None when rollover is
    not defined (custom/event)."""
    start, end = _budget_window(budget)
    if budget.period_kind == 'monthly':
        nxt = date(budget.year + (budget.month == 12), budget.month % 12 + 1, 1)
        return nxt, date(end.year + (end.month == 12), end.month % 12 + 1, 1), nxt.month, nxt.year
    if budget.period_kind == 'weekly':
        return end, end + timedelta(days=7), end.month, end.year
    if budget.period_kind == 'daily':
        return end, end + timedelta(days=1), end.month, end.year
    if budget.period_kind == 'salary':
        nxt = date(end.year, end.month, budget.salary_day or 1)
        return end, date(nxt.year + (nxt.month == 12), nxt.month % 12 + 1, budget.salary_day or 1), nxt.month, nxt.year
    return None


def _budget_scope_key(user_id, category, subcategory_id, account_id, kind, start):
    """Existing-budget lookup for the (scope, window) identity."""
    return Budget.query.filter(
        Budget.user_id == user_id, Budget.period_kind == kind,
        Budget.period_start == start,
        db.func.lower(db.func.trim(db.func.coalesce(Budget.category, ''))) == (category or '').strip().lower(),
        Budget.subcategory_id.is_(None) if subcategory_id is None else Budget.subcategory_id == subcategory_id,
        Budget.account_id.is_(None) if account_id is None else Budget.account_id == account_id,
    )


def _budget_subcategory(user_id, data, category, existing=None):
    """Phase 3 remainder: validate a subcategory scope (must belong to
    the budget's parent category). Absent key keeps existing on update."""
    if 'subcategoryId' not in data and 'subcategory' not in data:
        return existing.subcategory_id if existing else None
    if data.get('subcategoryId') in (None, ''):
        if data.get('subcategory') in (None, ''):
            return None
    from taxonomy import resolve_subcategory
    sub_id, _name = resolve_subcategory(
        user_id, 'expense', category,
        data.get('subcategoryId'), data.get('subcategory'))
    return sub_id


def _budget_account(user_id, data, existing=None):
    if 'accountId' not in data:
        return existing.account_id if existing else None
    return owned_account_id(user_id, data.get('accountId'))


def _budget_view(budget):
    from taxonomy import subcategory_view as _sub_view
    carried = budget.carried_from_previous or ZERO_MONEY
    start, end = _budget_window(budget)
    sub = _sub_view(budget.user_id, budget.subcategory_id) if budget.subcategory_id else None
    return {
        'id': budget.id,
        'category': budget.category or '',
        'subcategoryId': budget.subcategory_id,
        'subcategory': sub['name'] if sub else None,
        'accountId': budget.account_id,
        'periodKind': budget.period_kind,
        'periodStart': start.isoformat(),
        'periodEnd': end.isoformat(),
        'eventLabel': budget.event_label,
        'salaryDay': budget.salary_day,
        'amount': budget.amount,
        # Checkpoint 3.2: effective limit includes carried-forward money.
        'carriedFromPrevious': carried,
        'effectiveAmount': budget.amount + carried,
        'month': budget.month,
        'year': budget.year,
    }


@api_bp.route('/budgets', methods=['GET'])
@jwt_required()
def get_budgets():
    user_id = get_jwt_identity()
    try:
        budgets = apply_pagination(Budget.query.filter_by(user_id=user_id).order_by(Budget.id)).all()
    except ValueError as error:
        return jsonify(error=str(error)), 400
    rows = []
    for budget in budgets:
        row = _budget_view(budget)
        if request.args.get('includeActuals') == '1':
            spent = _get_budget_spent(user_id, budget)
            effective = row['effectiveAmount']
            row.update(spent=spent, remaining=effective - spent,
                       percentage=float(spent * 100 / effective) if effective > 0 else 0)
        rows.append(row)
    return jsonify(budgets=rows), 200


@api_bp.route('/budgets', methods=['POST'])
@jwt_required()
def add_budget():
    user_id = get_jwt_identity()
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error="Expected a JSON object"), 400

    if not data.get('amount'):
        return jsonify({'error': 'Amount is required'}), 400

    try:
        User.query.filter_by(id=user_id).with_for_update().first()
        category = (data.get('category') or '').strip()
        kind, start, end, month, year, salary_day, event_label = _resolve_budget_window(data)
        subcategory_id = _budget_subcategory(user_id, data, category)
        account_id = _budget_account(user_id, data)
        existing = _budget_scope_key(user_id, category, subcategory_id, account_id,
                                     kind, start).with_for_update().first()
        if existing:
            db.session.rollback()
            return jsonify(error='A budget already exists for this category and period. Edit it instead.'), 409
        budget = Budget(
            user_id=user_id,
            category=category,
            subcategory_id=subcategory_id,
            account_id=account_id,
            period_kind=kind, period_start=start, period_end=end,
            event_label=event_label, salary_day=salary_day,
            amount=positive_amount(data['amount']),
            month=month, year=year,
        )
        db.session.add(budget)

        create_notification(user_id, f"Budget created: ₹{budget.amount} for {budget.category or 'Total'}", 'budget_created')
        db.session.commit()

        return jsonify(_budget_view(budget)), 201
    except IntegrityError:
        # Checkpoint 1C.2 backstop: UNIQUE(user_id, category_key, month, year)
        # fired despite the locked pre-check (e.g. concurrent create).
        db.session.rollback()
        return jsonify(error='A budget already exists for this category and month. Edit it instead.'), 409
    except (ValueError, TypeError):
        db.session.rollback()
        return jsonify(error='Enter valid amounts, dates and periods'), 400
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Database operation failed')
        return jsonify(error='Could not complete the request'), 500


@api_bp.route('/budgets/<int:budget_id>', methods=['PUT'])
@jwt_required()
def update_budget(budget_id):
    user_id = get_jwt_identity()
    budget = Budget.query.filter_by(id=budget_id, user_id=user_id).first()

    if not budget:
        return jsonify({'error': 'Budget not found'}), 404

    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error="Expected a JSON object"), 400
    try:
        User.query.filter_by(id=user_id).with_for_update().first()
        budget = Budget.query.filter_by(id=budget_id, user_id=user_id).with_for_update().first()
        if not budget:
            db.session.rollback()
            return jsonify({'error': 'Budget not found'}), 404
        category = data.get('category', budget.category or '').strip()
        kind, start, end, month, year, salary_day, event_label = _resolve_budget_window(
            data, existing=budget)
        subcategory_id = _budget_subcategory(user_id, data, category, existing=budget)
        account_id = _budget_account(user_id, data, existing=budget)
        existing = _budget_scope_key(user_id, category, subcategory_id, account_id,
                                     kind, start).filter(Budget.id != budget.id).with_for_update().first()
        if existing:
            db.session.rollback()
            return jsonify(error='A budget already exists for this category and period. Edit it instead.'), 409
        budget.category = category
        budget.subcategory_id = subcategory_id
        budget.account_id = account_id
        budget.period_kind = kind
        budget.period_start, budget.period_end = start, end
        budget.event_label, budget.salary_day = event_label, salary_day
        budget.amount = positive_amount(data.get('amount', budget.amount))
        budget.month, budget.year = month, year
        db.session.commit()

        return jsonify(_budget_view(budget)), 200
    except IntegrityError:
        # Checkpoint 1C.2 backstop (see add_budget).
        db.session.rollback()
        return jsonify(error='A budget already exists for this category and month. Edit it instead.'), 409
    except (ValueError, TypeError):
        db.session.rollback()
        return jsonify(error='Enter valid amounts, dates and periods'), 400
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Database operation failed')
        return jsonify(error='Could not complete the request'), 500


@api_bp.route('/budgets/<int:budget_id>/rollover', methods=['POST'])
@jwt_required()
def rollover_budget(budget_id):
    """Checkpoint 3.2: explicitly carry unused budget forward one month.

    Carries min(requested, remaining) where remaining = effective limit
    (amount + already-carried) - spent this month, clamped at zero.
    The carried sum is deducted from this budget's own amount and added
    to next month's same-category budget (created with amount 0 own
    envelope if missing). Overspent budgets carry nothing (400).
    Returns the target month's budget view.
    """
    user_id = get_jwt_identity()
    data = request.get_json(silent=True)
    if data is None:
        data = {}
    if not isinstance(data, dict):
        return jsonify(error="Expected a JSON object"), 400
    try:
        User.query.filter_by(id=user_id).with_for_update().first()
        budget = Budget.query.filter_by(id=budget_id, user_id=user_id).first()
        if not budget:
            return jsonify(error='Budget not found'), 404

        effective = budget.amount + (budget.carried_from_previous or ZERO_MONEY)
        spent = _get_budget_spent(user_id, budget)
        remaining = effective - spent
        if remaining <= 0:
            db.session.rollback()
            return jsonify(error='Nothing unused to carry forward: this budget is fully spent or overspent.'), 400

        requested_raw = data.get('amount')
        if requested_raw in (None, ''):
            carry = remaining
        else:
            carry = positive_amount(requested_raw)
            if carry > remaining:
                db.session.rollback()
                return jsonify(error='Carry amount exceeds the unused budget.'), 400

        # Phase 3 remainder (user decision 2026-12-12): carry into the
        # NEXT window of the same kind/scope; custom/event have no next
        # window (400). Monthly behavior is unchanged.
        nxt = _next_budget_window(budget)
        if nxt is None:
            db.session.rollback()
            return jsonify(error='Rollover is not supported for custom or event budgets.'), 400
        next_start, next_end, next_month, next_year = nxt

        target = _budget_scope_key(
            user_id, budget.category or '', budget.subcategory_id,
            budget.account_id, budget.period_kind, next_start).with_for_update().first()
        if target is None:
            target = Budget(user_id=user_id, category=budget.category or '',
                            subcategory_id=budget.subcategory_id,
                            account_id=budget.account_id,
                            period_kind=budget.period_kind,
                            period_start=next_start, period_end=next_end,
                            event_label=budget.event_label,
                            salary_day=budget.salary_day,
                            amount=ZERO_MONEY, carried_from_previous=carry,
                            month=next_month, year=next_year)
            db.session.add(target)
        else:
            target.carried_from_previous = (target.carried_from_previous or ZERO_MONEY) + carry

        # Deduct from the source's own envelope (effective stays honest:
        # carried portions already received are not re-carryable twice
        # because remaining above nets spent against the full effective).
        new_own = budget.amount - carry
        if new_own < 0:
            # Carry exceeds own envelope: draw down carried-in money first
            # by reducing effective via own amount floor at zero, and
            # reduce carried_from_previous by the excess.
            excess = -new_own
            new_carried = (budget.carried_from_previous or ZERO_MONEY) - excess
            if new_carried < 0:
                db.session.rollback()
                return jsonify(error='Carry amount exceeds the unused budget.'), 400
            budget.carried_from_previous = new_carried
            new_own = ZERO_MONEY
        budget.amount = new_own
        db.session.commit()
        return jsonify(_budget_view(target)), 200
    except IntegrityError:
        db.session.rollback()
        return jsonify(error='A budget already exists for this category and month. Edit it instead.'), 409
    except (ValueError, TypeError):
        db.session.rollback()
        return jsonify(error='Enter a valid carry-forward amount'), 400
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Budget rollover failed')
        return jsonify(error='Could not carry the budget forward'), 500


@api_bp.route('/budgets/<int:budget_id>', methods=['DELETE'])
@jwt_required()
def delete_budget(budget_id):
    user_id = get_jwt_identity()
    budget = Budget.query.filter_by(id=budget_id, user_id=user_id).first()

    if not budget:
        return jsonify({'error': 'Budget not found'}), 404

    try:
        db.session.delete(budget)
        db.session.commit()
        return jsonify({'message': 'Budget deleted successfully'}), 200
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Database operation failed')
        return jsonify(error='Could not complete the request'), 500


@api_bp.route('/budget-analysis', methods=['GET', 'POST'])
@jwt_required()
def budget_analysis():
    user_id = get_jwt_identity()
    current_month = datetime.now().month
    current_year = datetime.now().year

    refresh_notifications = request.method == 'POST'
    if refresh_notifications:
        db.session.query(User).filter_by(id=user_id).with_for_update().one()

    budgets = Budget.query.filter_by(
        user_id=user_id, month=current_month, year=current_year
    ).all()

    # AUDIT-R1 interest folding now happens inside _get_budget_spent.
    analysis = []
    for budget in budgets:
        # Phase 3 remainder: spent honors the budget's own window/scope
        # (monthly rows are unchanged in effect).
        spent = _get_budget_spent(user_id, budget)
        # Checkpoint 3.2: effective limit = own envelope + carried-forward.
        carried = budget.carried_from_previous or ZERO_MONEY
        effective = budget.amount + carried
        remaining = effective - spent
        percentage = (spent / effective * 100) if effective > 0 else Decimal('0')

        analysis.append({
            'category': budget.category or 'Total',
            'subcategoryId': budget.subcategory_id,
            'accountId': budget.account_id,
            'periodKind': budget.period_kind,
            'budgeted': budget.amount,
            'carriedFromPrevious': carried,
            'effectiveLimit': effective,
            'spent': spent,
            'remaining': remaining,
            # Percentages are ratios, not money: keep them JSON numbers
            # (Checkpoint 1C.1 covers monetary fields only).
            'percentage': float(round(percentage, 1))
        })

        if refresh_notifications and percentage >= 90:
            limit_reached = percentage >= 100
            kind = 'budget_exceeded' if limit_reached else 'budget_warning'
            status = 'reached its limit' if limit_reached else 'is at least 90% used'
            message = f"{budget.category or 'Total'} budget for {current_year}-{current_month:02d} {status}."
            # Singleton per budget+period+kind (Checkpoint 1C.2). The user
            # row lock above serializes callers; the dedupe_key unique
            # constraint is the backstop, and create_notification is
            # savepoint-safe if a race still slips through.
            create_notification(
                user_id, message, kind,
                dedupe_key=f'budget:{budget.id}:{current_year}-{current_month:02d}:{kind}')

    if refresh_notifications:
        db.session.commit()

    return jsonify({'budget_analysis': analysis}), 200


# =============================================
# SAVING GOALS ROUTES
# =============================================

def _goal_view(goal):
    """Checkpoint 3.3: goal payload plus derived monthly contribution plan.

    Plan = ceil(remaining / whole months until target_date), computed
    live — never stored. Past-due incomplete goals report the full
    remainder due now (months_remaining 0)."""
    today = datetime.now().date()
    remaining = goal.target_amount - goal.current_amount
    if remaining < 0:
        remaining = ZERO_MONEY
    months = (goal.target_date.year - today.year) * 12 + (goal.target_date.month - today.month)
    if goal.target_date.day > today.day:
        months += 1
    if goal.completed:
        monthly = ZERO_MONEY
    elif months <= 0:
        monthly = remaining
    else:
        monthly = (remaining / Decimal(months)).quantize(Decimal('0.01'), rounding='ROUND_CEILING')
    return {
        'id': goal.id,
        'title': goal.title,
        'target_amount': goal.target_amount,
        'current_amount': goal.current_amount,
        'target_date': goal.target_date.strftime('%Y-%m-%d'),
        'completed': goal.completed,
        'priority': goal.priority,
        'pocket_id': goal.pocket_id,
        'account_id': goal.account_id,
        'kind': goal.kind,
        'remaining_amount': remaining,
        'months_remaining': max(months, 0),
        'suggested_monthly': monthly,
    }


def _parse_goal_priority(data, default):
    raw = data.get('priority', default)
    if type(raw) is not int or not 1 <= raw <= 5:
        raise ValueError('Priority must be a whole number from 1 (highest) to 5 (lowest)')
    return raw


def _parse_goal_pocket(user_id, data, default=None):
    raw = data.get('pocketId', default)
    if raw in (None, ''):
        return None
    if type(raw) is not int:
        raise ValueError('Choose a savings pocket you own')
    pocket = SavingsPocket.query.filter_by(id=raw, user_id=user_id).first()
    if pocket is None:
        raise ValueError('Choose a savings pocket you own')
    return pocket.id


def _parse_goal_account(user_id, data, default=None):
    """Phase 3 remainder: optional direct account link."""
    raw = data.get('accountId', default)
    if raw in (None, ''):
        return None
    return owned_account_id(user_id, raw)


def _resolve_goal_links(user_id, data, existing=None):
    """Mutual exclusion: pocket implies its account; an explicit
    account link and pocket link cannot both be set."""
    pocket_id = _parse_goal_pocket(
        user_id, data, existing.pocket_id if existing else None)
    account_id = _parse_goal_account(
        user_id, data, existing.account_id if existing else None)
    if pocket_id and account_id:
        raise ValueError('Link either a pocket or an account, not both')
    if pocket_id:
        pocket = SavingsPocket.query.filter_by(id=pocket_id, user_id=user_id).first()
        account_id = pocket.account_id if pocket else None
    return pocket_id, account_id


def _parse_goal_kind(data, default='goal'):
    raw = data.get('kind', default)
    if raw not in ('goal', 'emergency_fund'):
        raise ValueError('Goal kind must be goal or emergency_fund')
    return raw


@api_bp.route('/saving-goals', methods=['GET'])
@jwt_required()
def get_saving_goals():
    user_id = get_jwt_identity()
    # Checkpoint 3.3: highest priority first, then nearest deadline.
    # AUDIT-R3: bounded by default.
    try:
        goals_query = SavingGoal.query.filter_by(user_id=user_id).order_by(
            SavingGoal.priority.asc(), SavingGoal.target_date.asc(),
            SavingGoal.created_at.desc(), SavingGoal.id.desc())
        goals = apply_pagination(goals_query).all()
    except ValueError as error:
        return jsonify(error=str(error)), 400
    return jsonify({'saving_goals': [_goal_view(g) for g in goals]}), 200


@api_bp.route('/saving-goals', methods=['POST'])
@jwt_required()
def add_saving_goal():
    user_id = get_jwt_identity()
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error="Expected a JSON object"), 400

    if not data.get('title') or not data.get('target_amount') or not data.get('target_date'):
        return jsonify({'error': 'Title, target amount, and target date are required'}), 400

    try:
        pocket_id, account_id = _resolve_goal_links(user_id, data)
        goal = SavingGoal(
            user_id=user_id,
            title=data['title'].strip() if isinstance(data['title'], str) else data['title'],
            target_amount=positive_amount(data['target_amount']),
            current_amount=nonnegative_amount(data.get('current_amount', 0)),
            target_date=datetime.strptime(data['target_date'], '%Y-%m-%d').date(),
            priority=_parse_goal_priority(data, 3),
            pocket_id=pocket_id,
            account_id=account_id,
            kind=_parse_goal_kind(data),
            completed=False
        )
        goal.completed = goal.current_amount >= goal.target_amount
        db.session.add(goal)

        create_notification(user_id, f"🎯 New saving goal created: {goal.title} - ₹{goal.target_amount}", 'goal_created')
        db.session.commit()

        return jsonify(_goal_view(goal)), 201
    except (ValueError, TypeError):
        db.session.rollback()
        return jsonify(error='Enter valid amounts, dates and periods'), 400
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Database operation failed')
        return jsonify(error='Could not complete the request'), 500


@api_bp.route('/saving-goals/<int:goal_id>', methods=['PUT'])
@jwt_required()
def update_saving_goal(goal_id):
    user_id = get_jwt_identity()
    goal = SavingGoal.query.filter_by(id=goal_id, user_id=user_id).first()

    if not goal:
        return jsonify({'error': 'Saving goal not found'}), 404

    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error="Expected a JSON object"), 400
    try:
        # Serialize with other per-user dedupe writes (Checkpoint 1C.2);
        # SQLite ignores FOR UPDATE, MySQL serializes on the user row.
        User.query.filter_by(id=user_id).with_for_update().first()
        _title = data.get('title', goal.title)
        goal.title = _title.strip() if isinstance(_title, str) else _title
        goal.target_amount = positive_amount(data.get('target_amount', goal.target_amount))
        goal.current_amount = nonnegative_amount(data.get('current_amount', goal.current_amount))
        if data.get('target_date'):
            goal.target_date = datetime.strptime(data['target_date'], '%Y-%m-%d').date()
        if 'priority' in data:
            goal.priority = _parse_goal_priority(data, goal.priority)
        if 'pocketId' in data or 'accountId' in data:
            pocket_id, account_id = _resolve_goal_links(user_id, data, existing=goal)
            goal.pocket_id, goal.account_id = pocket_id, account_id
        if 'kind' in data:
            goal.kind = _parse_goal_kind(data, goal.kind)

        was_completed = goal.completed
        goal.completed = goal.current_amount >= goal.target_amount
        if goal.completed and not was_completed:
            message = f"You reached your saving goal: {goal.title}!"
            # Singleton per goal (Checkpoint 1C.2): re-completing after
            # lowering does not spam a second notification for the same
            # goal, matching the previous existence-check behavior.
            create_notification(user_id, message, 'goal_completed',
                                dedupe_key=f'goal_completed:{goal.id}')

        db.session.commit()

        return jsonify(_goal_view(goal)), 200
    except (ValueError, TypeError):
        db.session.rollback()
        return jsonify(error='Enter valid amounts, dates and periods'), 400
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Database operation failed')
        return jsonify(error='Could not complete the request'), 500


@api_bp.route('/saving-goals/<int:goal_id>', methods=['DELETE'])
@jwt_required()
def delete_saving_goal(goal_id):
    user_id = get_jwt_identity()
    goal = SavingGoal.query.filter_by(id=goal_id, user_id=user_id).first()

    if not goal:
        return jsonify({'error': 'Saving goal not found'}), 404

    try:
        db.session.delete(goal)
        db.session.commit()
        return jsonify({'message': 'Saving goal deleted successfully'}), 200
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Database operation failed')
        return jsonify(error='Could not complete the request'), 500


# Checkpoint 3.3: essential expenses for emergency-fund coverage.
# Fixed, documented category set (case-insensitive); refunds net via
# the signed expense_amount() expression.
ESSENTIAL_CATEGORIES = ('bills', 'utilities', 'rent', 'housing', 'health',
                        'medical', 'transport', 'education', 'insurance', 'food')


@api_bp.route('/emergency-fund/coverage', methods=['GET'])
@jwt_required()
def emergency_fund_coverage():
    """Coverage calculator (read-only; suggestions never auto-apply).

    Essential monthly spend = average signed spend in ESSENTIAL_CATEGORIES
    over the last 3 complete calendar months. Target = that average ×
    target_months (query param, 1..24, default 6). Current emergency
    savings = emergency_fund goals' current + positive balances of
    savings-kind accounts + pocket reservations held on savings accounts
    (counted once — pockets reserve inside accounts, never add money).
    Gap = max(target - current, 0)."""
    user_id = get_jwt_identity()
    try:
        target_months = int(request.args.get('targetMonths', 6))
        if not 1 <= target_months <= 24:
            raise ValueError
    except (TypeError, ValueError):
        return jsonify(error='Target months must be between 1 and 24'), 400

    today = datetime.now().date()
    window_months = []
    year, month = today.year, today.month
    for _ in range(3):
        month -= 1
        if month == 0:
            month, year = 12, year - 1
        window_months.append((month, year))

    monthly_essentials = []
    for win_month, win_year in window_months:
        query = db.session.query(db.func.sum(expense_amount())).filter(
            Transaction.user_id == user_id,
            *month_bounds(Transaction.date, win_month, win_year),
            db.func.lower(db.func.trim(Transaction.category)).in_(ESSENTIAL_CATEGORIES))
        monthly_essentials.append(query.scalar() or ZERO_MONEY)
    average = (sum(monthly_essentials, ZERO_MONEY) / Decimal(3)).quantize(Decimal('0.01'))
    target = (average * Decimal(target_months)).quantize(Decimal('0.01'))

    goal_current = db.session.query(db.func.sum(SavingGoal.current_amount)).filter(
        SavingGoal.user_id == user_id, SavingGoal.kind == 'emergency_fund').scalar() or ZERO_MONEY

    from accounts import _account_balances
    balances = _account_balances(user_id, today)
    savings_accounts = Account.query.filter_by(user_id=user_id, kind='savings').all()
    savings_balances = sum((max(balances.get(a.id, ZERO_MONEY), ZERO_MONEY)
                            for a in savings_accounts), ZERO_MONEY)
    savings_account_ids = {a.id for a in savings_accounts}
    pocket_reserved = ZERO_MONEY
    if savings_account_ids:
        pocket_reserved = db.session.query(db.func.sum(SavingsPocket.reserved_amount)).filter(
            SavingsPocket.user_id == user_id,
            SavingsPocket.account_id.in_(savings_account_ids)).scalar() or ZERO_MONEY

    current = goal_current + savings_balances + pocket_reserved
    gap = target - current
    if gap < 0:
        gap = ZERO_MONEY
    months_covered = float((current / average).quantize(Decimal('0.1'))) if average > 0 else 0.0
    return jsonify({
        'essentialCategories': list(ESSENTIAL_CATEGORIES),
        'windowMonths': [f'{y}-{m:02d}' for m, y in window_months],
        'monthlyEssentials': monthly_essentials,
        'averageMonthlyEssential': average,
        'targetMonths': target_months,
        'targetAmount': target,
        'goalCurrent': goal_current,
        'savingsAccountBalances': savings_balances,
        'pocketReservedOnSavings': pocket_reserved,
        'currentEmergencySavings': current,
        'monthsCovered': months_covered,
        'gapAmount': gap,
    }), 200


# =============================================
# NOTIFICATION ROUTES
# =============================================

@api_bp.route('/notifications', methods=['GET'])
@jwt_required()
def get_notifications():
    user_id = get_jwt_identity()
    try:
        notifications = apply_pagination(Notification.query.filter_by(user_id=user_id).order_by(
            Notification.created_at.desc(), Notification.id.desc()), default_limit=50).all()
    except ValueError as error:
        return jsonify(error=str(error)), 400

    unread_count = Notification.query.filter_by(user_id=user_id, read=False).count()
    return jsonify({
        'unread_count': unread_count,
        'notifications': [{
            'id': n.id,
            'message': n.message,
            'type': n.type,
            'read': n.read,
            'created_at': n.created_at.isoformat()
        } for n in notifications]
    }), 200


@api_bp.route('/notifications/mark-read', methods=['POST'])
@jwt_required()
def mark_notifications_read():
    user_id = get_jwt_identity()
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error="Expected a JSON object"), 400
    notification_ids = data.get('notification_ids', [])
    if not isinstance(notification_ids, list) or any(type(value) is not int or value < 1 for value in notification_ids):
        return jsonify(error='notification_ids must be an array of positive integers'), 400

    try:
        if notification_ids:
            Notification.query.filter(
                Notification.id.in_(notification_ids),
                Notification.user_id == user_id
            ).update({Notification.read: True}, synchronize_session='fetch')
        else:
            # Mark all as read
            Notification.query.filter_by(
                user_id=user_id, read=False
            ).update({Notification.read: True}, synchronize_session='fetch')

        db.session.commit()
        return jsonify({'message': 'Notifications marked as read'}), 200
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Database operation failed')
        return jsonify(error='Could not complete the request'), 500


# =============================================
# ACHIEVEMENT ROUTES
# =============================================

@api_bp.route('/achievements', methods=['GET', 'POST'])
@jwt_required()
def get_achievements():
    user_id = get_jwt_identity()

    if request.method == 'POST':
        db.session.query(User).filter_by(id=user_id).with_for_update().one()
        _check_and_award_achievements(user_id)
        db.session.commit()

    achievements = Achievement.query.filter_by(user_id=user_id).order_by(
        Achievement.date_earned.desc()
    ).all()

    return jsonify({
        'achievements': [{
            'id': a.id,
            'title': a.title,
            'description': a.description,
            'badge_type': a.badge_type,
            'date_earned': a.date_earned.isoformat()
        } for a in achievements]
    }), 200


def _check_and_award_achievements(user_id):
    """Check and award new achievements based on user activity."""
    existing_badges = {a.badge_type for a in Achievement.query.filter_by(user_id=user_id).with_for_update().all()}

    closed_month = datetime.now().date().replace(day=1) - timedelta(days=1)
    current_month, current_year = closed_month.month, closed_month.year

    # 1. Budget Master - stayed under budget for current month
    if 'budget_master' not in existing_badges:
        budgets = Budget.query.filter_by(user_id=user_id, month=current_month, year=current_year).all()
        if budgets:
            all_under = True
            for budget in budgets:
                # AUDIT-R1: _get_budget_spent folds derived interest into
                # Total/'Interest' budgets exactly once.
                spent = _get_budget_spent(user_id, budget, current_month, current_year)
                if spent > budget.amount + (budget.carried_from_previous or ZERO_MONEY):
                    all_under = False
                    break
            if all_under:
                _award_achievement(user_id, 'budget_master', 'Budget Master',
                                   'Stayed within all budgets for a full month!')

    # 2. Saving Goal Achieved
    if 'saving_goal_achieved' not in existing_badges:
        completed_goals = SavingGoal.query.filter_by(user_id=user_id, completed=True).count()
        if completed_goals > 0:
            _award_achievement(user_id, 'saving_goal_achieved', 'Goal Achiever',
                               'Completed your first saving goal!')

    # 3. Perfect Month - income > expenses (AUDIT-R1: derived loan
    # interest included once each way, principal excluded)
    if 'perfect_month' not in existing_badges:
        closed_start = date(current_year, current_month, 1)
        closed_end = date(current_year + (current_month == 12), current_month % 12 + 1, 1)
        closed_paid, closed_received = loan_interest_in_window(
            user_id, LoanRepayment.date, closed_start, closed_end)
        total_income = (db.session.query(db.func.sum(Income.amount)).filter(
            Income.user_id == user_id,
            *month_bounds(Income.date, current_month, current_year)
        ).scalar() or ZERO_MONEY) + _scalar_sum(closed_received)

        total_expenses = (db.session.query(db.func.sum(expense_amount())).filter(
            Transaction.user_id == user_id,
            *month_bounds(Transaction.date, current_month, current_year)
        ).scalar() or ZERO_MONEY) + _scalar_sum(closed_paid)

        if total_income > 0 and total_income > total_expenses:
            _award_achievement(user_id, 'perfect_month', 'Perfect Month',
                               'Your income exceeded your expenses this month!')

    # 4. Streak Master - 7+ transactions in last 7 days
    if 'streak_master' not in existing_badges:
        seven_days_ago = datetime.now().date() - timedelta(days=6)
        distinct_days = db.session.query(db.func.count(db.distinct(Transaction.date))).filter(
            Transaction.user_id == user_id,
            Transaction.date >= seven_days_ago,
            Transaction.date <= datetime.now().date()
        ).scalar() or 0
        if distinct_days >= 7:
            _award_achievement(user_id, 'streak_master', 'Streak Master',
                               'Logged transactions for 7 consecutive days!')


def _award_achievement(user_id, badge_type, title, description):
    """Award an achievement and create a notification (Checkpoint 1C.2).

    Idempotent: UNIQUE(user_id, badge_type) plus a savepoint means a
    repeated/concurrent award adds nothing and never aborts the caller.
    Returns True only when the badge was newly awarded.
    """
    if Achievement.query.filter_by(user_id=user_id, badge_type=badge_type).first() is not None:
        return False
    achievement = Achievement(
        user_id=user_id,
        title=title,
        description=description,
        badge_type=badge_type
    )
    try:
        with db.session.begin_nested():
            db.session.add(achievement)
            db.session.flush()
    except IntegrityError:
        db.session.expunge(achievement)
        return False
    create_notification(user_id, f"🏆 Achievement unlocked: {title}!", 'achievement',
                        dedupe_key=f'achievement:{badge_type}')
    return True


# =============================================
# FINANCIAL INSIGHTS ROUTES
# =============================================

@api_bp.route('/financial-insights', methods=['GET'])
@jwt_required()
def get_financial_insights():
    user_id = get_jwt_identity()
    insights = []

    current_month = datetime.now().month
    current_year = datetime.now().year

    # Calculate totals (AUDIT-R1: derived loan interest included once
    # each way; savings-rate meaning is unchanged).
    month_start = date(current_year, current_month, 1)
    month_end = date(current_year + (current_month == 12), current_month % 12 + 1, 1)
    paid_month, received_month = loan_interest_in_window(
        user_id, LoanRepayment.date, month_start, month_end)
    interest_paid = _scalar_sum(paid_month)
    interest_received = _scalar_sum(received_month)

    total_income = (db.session.query(db.func.sum(Income.amount)).filter(
        Income.user_id == user_id,
        *month_bounds(Income.date, current_month, current_year)
    ).scalar() or ZERO_MONEY) + interest_received

    total_expenses = (db.session.query(db.func.sum(expense_amount())).filter(
        Transaction.user_id == user_id,
        *month_bounds(Transaction.date, current_month, current_year)
    ).scalar() or ZERO_MONEY) + interest_paid

    # 1. Savings rate
    if total_income > 0:
        savings_rate = ((total_income - total_expenses) / total_income) * 100
        if savings_rate >= 20:
            insights.append({
                'type': 'positive',
                'title': 'Great Savings Rate!',
                'description': f'You\'re saving {savings_rate:.1f}% of your income this month. That\'s excellent financial health!'
            })
        elif savings_rate >= 0:
            insights.append({
                'type': 'suggestion',
                'title': 'Room for Improvement',
                'description': f'Your savings rate is {savings_rate:.1f}%. Try to save at least 20% of your income for financial security.'
            })
        else:
            insights.append({
                'type': 'warning',
                'title': 'Spending Exceeds Income',
                'description': f'You\'ve spent ₹{abs(total_income - total_expenses):.2f} more than your income this month. Consider reducing expenses.'
            })

    # 2. Top expense category (AUDIT-R1: derived interest participates
    # under the 'Interest' category)
    category_rows = db.session.query(
        Transaction.category,
        db.func.sum(expense_amount()).label('total')
    ).filter(
        Transaction.user_id == user_id,
        *month_bounds(Transaction.date, current_month, current_year)
    ).group_by(Transaction.category).all()
    candidates = [(row.category, row.total or ZERO_MONEY) for row in category_rows]
    if interest_paid > 0:
        candidates.append((INTEREST_LABEL, interest_paid))
    top_category = max(candidates, key=lambda c: c[1], default=None)

    if top_category:
        category_percentage = (top_category[1] / total_expenses * 100) if total_expenses > 0 else 0
        insights.append({
            'type': 'information',
            'title': f'Top Spending: {top_category[0]}',
            'description': f'{top_category[0]} is your highest expense category at ₹{top_category[1]:.2f} ({category_percentage:.1f}% of total expenses).'
        })

    # 3. Monthly comparison with previous month
    prev_month = current_month - 1 if current_month > 1 else 12
    prev_year = current_year if current_month > 1 else current_year - 1

    prev_start = date(prev_year, prev_month, 1)
    prev_end = date(prev_year + (prev_month == 12), prev_month % 12 + 1, 1)
    prev_paid, _ = loan_interest_in_window(user_id, LoanRepayment.date, prev_start, prev_end)
    prev_expenses = (db.session.query(db.func.sum(expense_amount())).filter(
        Transaction.user_id == user_id,
        *month_bounds(Transaction.date, prev_month, prev_year)
    ).scalar() or ZERO_MONEY) + _scalar_sum(prev_paid)

    if prev_expenses > 0:
        change = ((total_expenses - prev_expenses) / prev_expenses) * 100
        if change > 15:
            insights.append({
                'type': 'warning',
                'title': 'Spending Increased',
                'description': f'Your spending increased by {change:.1f}% compared to last month. Review your expenses to identify areas to cut back.'
            })
        elif change < -10:
            insights.append({
                'type': 'positive',
                'title': 'Spending Decreased',
                'description': f'Great job! Your spending decreased by {abs(change):.1f}% compared to last month.'
            })

    # 4. Budget adherence insight
    budgets = Budget.query.filter_by(user_id=user_id, month=current_month, year=current_year).all()
    if budgets:
        on_track = sum(1 for b in budgets if _get_budget_spent(user_id, b, current_month, current_year) <= b.amount + (b.carried_from_previous or ZERO_MONEY))
        insights.append({
            'type': 'positive' if on_track == len(budgets) else 'suggestion',
            'title': 'Budget Adherence',
            'description': f'You\'re on track with {on_track} out of {len(budgets)} budgets this month.'
        })

    # 5. If no data yet
    if not insights:
        insights.append({
            'type': 'information',
            'title': 'Start Tracking',
            'description': 'Add income and expenses to get personalized financial insights and recommendations.'
        })

    return jsonify({'insights': insights}), 200


def _get_budget_spent(user_id, budget, month=None, year=None):
    """Spent within the budget's window (Phase 3 remainder scopes).

    Category match is exact on the denormalized string; subcategory
    budgets additionally require the entry's subcategory; wallet
    budgets only count entries funded from that account (card charges
    have no account and never count). Derived paid interest belongs to
    Total/'Interest' budgets (AUDIT-R1 rule), scoped by window."""
    start, end = _budget_window(budget)
    query = db.session.query(db.func.sum(expense_amount())).filter(
        Transaction.user_id == user_id,
        Transaction.date >= start, Transaction.date < end,
    )
    if budget.category:
        query = query.filter(Transaction.category == budget.category)
    if budget.subcategory_id:
        query = query.filter(Transaction.subcategory_id == budget.subcategory_id)
    if budget.account_id:
        query = query.filter(Transaction.account_id == budget.account_id)
    spent = query.scalar() or ZERO_MONEY
    if not budget.account_id and (
            not budget.category
            or (budget.category or '').strip().lower() == INTEREST_LABEL.lower()):
        paid, _ = loan_interest_in_window(user_id, LoanRepayment.date, start, end)
        spent += _scalar_sum(paid)
    return spent


# =============================================
# PAYMENT METHOD ANALYSIS
# =============================================

@api_bp.route('/payment-method-analysis', methods=['GET'])
@jwt_required()
def payment_method_analysis():
    user_id = get_jwt_identity()
    current_month = datetime.now().month
    current_year = datetime.now().year

    results = db.session.query(
        Transaction.payment_method,
        db.func.sum(expense_amount()).label('total'),
        db.func.count(Transaction.id).label('count')
    ).filter(
        Transaction.user_id == user_id,
        *month_bounds(Transaction.date, current_month, current_year)
    ).group_by(Transaction.payment_method).all()
    results = [dict(method=r.payment_method, total=r.total or ZERO_MONEY, count=r.count)
               for r in results]
    # AUDIT-R1: derived paid interest appears under the 'Loan' method.
    month_start = date(current_year, current_month, 1)
    month_end = date(current_year + (current_month == 12), current_month % 12 + 1, 1)
    paid_month, _ = loan_interest_in_window(user_id, LoanRepayment.date, month_start, month_end)
    interest_paid = _scalar_sum(paid_month)
    loan_row = next((r for r in results if r['method'] == LOAN_METHOD), None)
    if interest_paid > 0:
        if loan_row is None:
            loan_row = dict(method=LOAN_METHOD, total=ZERO_MONEY, count=0)
            results.append(loan_row)
        loan_row['total'] += interest_paid

    total_spent = sum(r['total'] for r in results) if results else ZERO_MONEY

    analysis = [{
        'method': r['method'],
        'total': r['total'],
        'count': r['count'],
        'percentage': float(round((r['total'] / total_spent * 100) if total_spent > 0 else Decimal('0'), 1))
    } for r in results]

    return jsonify({'payment_method_analysis': analysis}), 200


# =============================================
# TRANSACTION UPDATE/DELETE ROUTES
# =============================================

@api_bp.route('/transactions/<int:transaction_id>', methods=['PUT'])
@jwt_required()
def update_transaction(transaction_id):
    user_id = get_jwt_identity()
    User.query.filter_by(id=user_id).with_for_update().first()
    transaction = Transaction.query.filter_by(id=transaction_id, user_id=user_id).first()

    if not transaction:
        return jsonify({'error': 'Transaction not found'}), 404

    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error="Expected a JSON object"), 400
    try:
        _before_txn = snapshot(transaction, 'expense')
        # Refunds retain their original funding source and cannot exceed it.
        amount = positive_amount(data.get('amount', transaction.amount))
        if transaction.refund_of is not None:
            original = Transaction.query.filter_by(id=transaction.refund_of, user_id=user_id).first()
            refunded = db.session.query(db.func.sum(Transaction.amount)).filter(
                Transaction.refund_of == transaction.refund_of,
                Transaction.id != transaction.id, Transaction.user_id == user_id).scalar() or ZERO_MONEY
            if original is None or amount + refunded > original.amount:
                return jsonify(error='Refund exceeds the remaining refundable amount.'), 400
            if data.get('accountId', transaction.account_id) != original.account_id:
                return jsonify(error='Refund funding account must match the original expense.'), 400
        else:
            refunded = db.session.query(db.func.sum(Transaction.amount)).filter_by(
                refund_of=transaction.id, user_id=user_id).scalar() or ZERO_MONEY
            if amount < refunded:
                return jsonify(error='Expense cannot be less than its refunds.'), 400
            if refunded and data.get('accountId', transaction.account_id) != transaction.account_id:
                return jsonify(error='Remove refunds before changing the funding account.'), 409
        if transaction.card_id is not None:
            if data.get('accountId') not in (None, ''):
                return jsonify(error='A card purchase cannot also debit an account.'), 400
            if transaction.refund_of is None:
                from accounts import _card_totals
                from models import CreditCard
                card = db.session.get(CreditCard, transaction.card_id)
                charges, payments = _card_totals(user_id, card)
                if charges - payments - transaction.amount + amount > card.credit_limit:
                    return jsonify(error='This charge exceeds the available credit limit.'), 400

        if 'payment_method' in data:
            data.setdefault('paymentMethod', data['payment_method'])
        if data.get('cardId', transaction.card_id) != transaction.card_id:
            return jsonify(error='Cannot change the linked card'), 409
        if transaction.card_id:
            from models import EmiPlan
            if amount != transaction.amount and EmiPlan.query.filter_by(user_id=user_id, transaction_id=transaction.id).first():
                return jsonify(error='Cannot resize a purchase with an EMI plan'), 409
            data['paymentMethod'] = transaction.payment_method
        elif data.get('paymentMethod') in ('Credit Card', 'Pay Later') and data['paymentMethod'] != transaction.payment_method:
            return jsonify(error='Use a linked card purchase instead'), 400
        if transaction.loan_fee_id:
            from models import Loan
            linked = Loan.query.filter_by(user_id=user_id, id=transaction.loan_fee_id).first()
            if (not linked or not data.get('accountId', transaction.account_id)
                    or date.fromisoformat(data.get('date', transaction.date.isoformat())) < linked.start_date):
                return jsonify(error='Invalid fee date or account'), 400
            data['category'], data['paymentMethod'] = 'Loan fees', 'Loan'
        _category = data.get('category', transaction.category)
        old_account = transaction.account_id
        old_date = transaction.date
        transaction.category = _category.strip() if isinstance(_category, str) else _category
        if 'accountId' in data:
            transaction.account_id = owned_account_id(user_id, data['accountId'])
        transaction.amount = positive_amount(data.get('amount', transaction.amount))
        if data.get('date'):
            transaction.date = datetime.strptime(data['date'], '%Y-%m-%d').date()
        transaction.payment_method = data.get('paymentMethod', data.get('payment_method', transaction.payment_method))
        transaction.notes = data.get('notes', transaction.notes)
        transaction.other_source = data.get('otherSource', transaction.other_source)
        # Phase 2.2: taxonomy only when the client sends it (existing
        # payloads without these keys keep current subcategory/tags).
        if 'subcategoryId' in data or 'subcategory' in data:
            from taxonomy import resolve_subcategory
            sub_id, _name = resolve_subcategory(
                user_id, 'expense', transaction.category,
                data.get('subcategoryId'), data.get('subcategory'))
            transaction.subcategory_id = sub_id
        db.session.flush(objects=[transaction])
        from accounts import assert_card_capacity
        assert_card_capacity(user_id, transaction.card_id, transaction.date)
        if 'tags' in data:
            from taxonomy import parse_tag_names, sync_entry_tags
            from models import TransactionTag
            sync_entry_tags(user_id, Transaction, TransactionTag, transaction.id,
                            parse_tag_names(data.get('tags')))
        record_change(user_id, 'expense', transaction.id, 'update', _before_txn,
                      snapshot(transaction, 'expense'))
        # AUDIT-R1: the new posture at the new date, and the old account
        # without this expense at the old date, must both fit pockets.
        assert_pocket_capacity(user_id, transaction.account_id, transaction.date)
        assert_pocket_capacity(user_id, old_account, old_date)
        db.session.commit()

        return jsonify({
            'id': transaction.id,
            'accountId': transaction.account_id,
            'category': transaction.category,
            'amount': transaction.amount,
            'date': transaction.date.strftime('%Y-%m-%d'),
            'paymentMethod': transaction.payment_method,
            'notes': transaction.notes
        }), 200
    except PocketCapacityError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 409
    except (ValueError, TypeError):
        db.session.rollback()
        return jsonify({'error': 'Enter a positive amount and a valid date'}), 400
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Failed to save entry")
        return jsonify({'error': 'Could not save entry'}), 500


@api_bp.route('/transactions/<int:transaction_id>', methods=['DELETE'])
@jwt_required()
def delete_transaction(transaction_id):
    user_id = get_jwt_identity()
    User.query.filter_by(id=user_id).with_for_update().first()
    transaction = Transaction.query.filter_by(id=transaction_id, user_id=user_id).first()

    if not transaction:
        return jsonify({'error': 'Transaction not found'}), 404

    # Checkpoint 2.3: an original expense with linked refunds cannot be
    # deleted out from under them; delete the refunds first.
    if transaction.refund_of is None and Transaction.query.filter_by(
            user_id=user_id, refund_of=transaction.id).first():
        return jsonify(error='This expense has refunds. Delete its refunds first.'), 409

    try:
        from models import EmiPlan
        from accounts import assert_card_capacity
        if EmiPlan.query.filter_by(user_id=user_id, transaction_id=transaction.id).first():
            return jsonify(error='This purchase has an EMI plan'), 409
        _before_delete_txn = snapshot(transaction, 'expense')
        deleted_account, deleted_date = transaction.account_id, transaction.date
        is_refund = transaction.refund_of is not None
        db.session.delete(transaction)
        db.session.flush()
        assert_card_capacity(user_id, transaction.card_id, transaction.date)
        record_change(user_id, 'expense', transaction_id, 'delete', _before_delete_txn, None)
        # AUDIT-R1: deleting a refund restores spending (lowers balance);
        # deleting an ordinary expense only raises it. Prove capacity
        # either way at the entry date.
        if is_refund:
            assert_pocket_capacity(user_id, deleted_account, deleted_date)
        db.session.commit()
        return jsonify({'message': 'Transaction deleted successfully'}), 200
    except PocketCapacityError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 409
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Database operation failed')
        return jsonify(error='Could not complete the request'), 500


@api_bp.route('/transactions/<int:transaction_id>/refund', methods=['POST'])
@jwt_required()
def refund_transaction(transaction_id):
    """Checkpoint 2.3: refund (part of) an owned ordinary expense.

    Creates a linked Transaction with refund_of set; category, account
    and payment method inherit from the original. Amount must be
    positive and no more than the not-yet-refunded remainder.
    """
    user_id = get_jwt_identity()
    User.query.filter_by(id=user_id).with_for_update().first()
    original = Transaction.query.filter_by(id=transaction_id, user_id=user_id).first()
    if not original:
        return jsonify({'error': 'Transaction not found'}), 404
    if original.refund_of is not None:
        return jsonify(error='A refund cannot itself be refunded.'), 400

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error='Expected a JSON object'), 400
    try:
        amount = positive_amount(data.get('amount', original.amount))
        refund_date = (datetime.strptime(data['date'], '%Y-%m-%d').date()
                       if data.get('date') else date.today())
        already_refunded = db.session.query(db.func.sum(Transaction.amount)).filter(
            Transaction.user_id == user_id, Transaction.refund_of == original.id
        ).scalar() or ZERO_MONEY
        if amount > original.amount - already_refunded:
            return jsonify(error='Refund exceeds the remaining refundable amount.'), 400
        refund = Transaction(
            user_id=user_id,
            account_id=original.account_id,
            card_id=original.card_id,
            refund_of=original.id,
            # Phase 2.2: refunds inherit subcategory (and tags below).
            subcategory_id=original.subcategory_id,
            category=original.category,
            amount=amount,
            date=refund_date,
            payment_method=original.payment_method,
            notes=data.get('notes', ''),
            other_source=original.other_source,
        )
        db.session.add(refund)
        db.session.flush()
        from taxonomy import sync_entry_tags, tags_for
        from models import TransactionTag
        sync_entry_tags(user_id, Transaction, TransactionTag, refund.id,
                        tags_for(user_id, Transaction, original.id))
        record_change(user_id, 'expense', refund.id, 'create', None,
                      snapshot(refund, 'expense'))
        # Check the historical balance after applying this credit and current reservations.
        assert_pocket_capacity(user_id, refund.account_id, refund_date)
        db.session.commit()
        return jsonify(id=refund.id, refundOf=refund.refund_of, amount=refund.amount,
                       category=refund.category, date=refund.date.isoformat()), 201
    except PocketCapacityError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 409
    except (ValueError, TypeError):
        db.session.rollback()
        return jsonify(error='Enter a positive refund amount and a valid date'), 400
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Refund failed')
        return jsonify(error='Could not record the refund'), 500


@api_bp.route('/transactions/filter', methods=['GET'])
@jwt_required()
def filter_transactions():
    user_id = get_jwt_identity()

    try:
        query = _entry_query(Transaction, user_id)
        transactions = apply_pagination(query.order_by(Transaction.date.desc(), Transaction.id.desc())).all()
    except ValueError as error:
        return jsonify(error=str(error)), 400

    # Phase 2.2: batch subcategory names + tags for the payload.
    from taxonomy import tags_map
    tag_map = tags_map(user_id, Transaction, [t.id for t in transactions])
    sub_ids = {t.subcategory_id for t in transactions if t.subcategory_id}
    sub_names = {}
    if sub_ids:
        from models import Category
        sub_names = {c.id: c.name for c in Category.query.filter(
            Category.id.in_(sub_ids), Category.user_id == user_id).all()}
    return jsonify({
        'transactions': [{
            'id': t.id,
            'accountId': t.account_id,
            'category': t.category,
            'subcategoryId': t.subcategory_id,
            'subcategory': sub_names.get(t.subcategory_id),
            'tags': tag_map.get(t.id, []),
            'amount': t.amount,
            'refundOf': t.refund_of, 'cardId': t.card_id,
            'date': t.date.strftime('%Y-%m-%d'),
            'paymentMethod': t.payment_method,
            'notes': t.notes
        } for t in transactions]
    }), 200


# =============================================
# INCOME UPDATE/DELETE ROUTES
# =============================================

@api_bp.route('/incomes/<int:income_id>', methods=['PUT'])
@jwt_required()
def update_income(income_id):
    user_id = get_jwt_identity()
    income = Income.query.filter_by(id=income_id, user_id=user_id).first()

    if not income:
        return jsonify({'error': 'Income not found'}), 404

    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error="Expected a JSON object"), 400
    # Checkpoint 3.1: an income with an approved allocation has its
    # amount/date/account/source locked (plans snapshot against them).
    # Notes and payment method stay editable.
    # AUDIT-R1: standard lock order first, then re-check under the lock.
    User.query.filter_by(id=user_id).with_for_update().first()
    income = Income.query.filter_by(id=income_id, user_id=user_id).first()
    if income is None:
        db.session.rollback()
        return jsonify({'error': 'Income not found'}), 404
    if approved_allocation_for(user_id, income.id):
        locked_fields = ('amount', 'date', 'accountId', 'source')
        if any(field in data for field in locked_fields):
            db.session.rollback()
            return jsonify(error='This income has an approved allocation; its amount, date, account and source are locked.'), 409
    try:
        _before_income = snapshot(income, 'income')
        old_account, old_date = income.account_id, income.date
        _source = data.get('source', income.source)
        income.source = _source.strip() if isinstance(_source, str) else _source
        if 'accountId' in data:
            income.account_id = owned_account_id(user_id, data['accountId'])
        income.amount = positive_amount(data.get('amount', income.amount))
        if data.get('date'):
            income.date = datetime.strptime(data['date'], '%Y-%m-%d').date()
        income.payment_method = data.get('paymentMethod', data.get('payment_method', income.payment_method))
        income.notes = data.get('notes', income.notes)
        income.other_source = data.get('otherSource', income.other_source)
        # Phase 2.2: taxonomy only when sent (allocated incomes lock
        # source above, but subcategory/tags stay editable — they do
        # not affect the approved allocation's snapshot fields).
        if 'subcategoryId' in data or 'subcategory' in data:
            from taxonomy import resolve_subcategory
            sub_id, _name = resolve_subcategory(
                user_id, 'income', income.source,
                data.get('subcategoryId'), data.get('subcategory'))
            income.subcategory_id = sub_id
        db.session.flush(objects=[income])
        if 'tags' in data:
            from taxonomy import parse_tag_names, sync_entry_tags
            from models import IncomeTag
            sync_entry_tags(user_id, Income, IncomeTag, income.id,
                            parse_tag_names(data.get('tags')))
        record_change(user_id, 'income', income.id, 'update', _before_income,
                      snapshot(income, 'income'))
        # AUDIT-R1: shrinking/moving income must not strand pockets.
        assert_pocket_capacity(user_id, income.account_id, income.date)
        assert_pocket_capacity(user_id, old_account, old_date)
        db.session.commit()

        return jsonify({
            'id': income.id,
            'accountId': income.account_id,
            'source': income.source,
            'amount': income.amount,
            'date': income.date.strftime('%Y-%m-%d'),
            'paymentMethod': income.payment_method,
            'notes': income.notes
        }), 200
    except PocketCapacityError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 409
    except (ValueError, TypeError):
        db.session.rollback()
        return jsonify({'error': 'Enter a positive amount and a valid date'}), 400
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Failed to save entry")
        return jsonify({'error': 'Could not save entry'}), 500


@api_bp.route('/incomes/<int:income_id>', methods=['DELETE'])
@jwt_required()
def delete_income(income_id):
    user_id = get_jwt_identity()
    income = Income.query.filter_by(id=income_id, user_id=user_id).first()

    if not income:
        return jsonify({'error': 'Income not found'}), 404

    # AUDIT-R1: lock first, re-check under the lock.
    User.query.filter_by(id=user_id).with_for_update().first()
    income = Income.query.filter_by(id=income_id, user_id=user_id).first()
    if income is None:
        db.session.rollback()
        return jsonify({'error': 'Income not found'}), 404
    # Checkpoint 3.1: approved allocations are permanent records; deleting
    # their income would orphan applied pocket/goal/budget effects.
    if approved_allocation_for(user_id, income.id):
        db.session.rollback()
        return jsonify(error='This income has an approved allocation and cannot be deleted.'), 409

    try:
        _before_delete_income = snapshot(income, 'income')
        deleted_account, deleted_date = income.account_id, income.date
        db.session.delete(income)
        db.session.flush()
        record_change(user_id, 'income', income_id, 'delete', _before_delete_income, None)
        # AUDIT-R1: deleting income lowers the balance; pockets must fit.
        assert_pocket_capacity(user_id, deleted_account, deleted_date)
        db.session.commit()
        return jsonify({'message': 'Income deleted successfully'}), 200
    except PocketCapacityError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 409
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Database operation failed')
        return jsonify(error='Could not complete the request'), 500


@api_bp.route('/incomes/filter', methods=['GET'])
@jwt_required()
def filter_incomes():
    user_id = get_jwt_identity()

    try:
        query = _entry_query(Income, user_id)
        incomes = apply_pagination(query.order_by(Income.date.desc(), Income.id.desc())).all()
    except ValueError as error:
        return jsonify(error=str(error)), 400

    from taxonomy import tags_map
    tag_map = tags_map(user_id, Income, [i.id for i in incomes])
    sub_ids = {i.subcategory_id for i in incomes if i.subcategory_id}
    sub_names = {}
    if sub_ids:
        from models import Category
        sub_names = {c.id: c.name for c in Category.query.filter(
            Category.id.in_(sub_ids), Category.user_id == user_id).all()}
    return jsonify({
        'incomes': [{
            'id': i.id,
            'accountId': i.account_id,
            'source': i.source,
            'subcategoryId': i.subcategory_id,
            'subcategory': sub_names.get(i.subcategory_id),
            'tags': tag_map.get(i.id, []),
            'amount': i.amount,
            'date': i.date.strftime('%Y-%m-%d'),
            'paymentMethod': i.payment_method,
            'notes': i.notes
        } for i in incomes]
    }), 200


@api_bp.get('/overview')
@jwt_required()
def overview():
    user_id = get_jwt_identity()
    today = date.today()
    try:
        month = int(request.args.get('month', today.month))
        year = int(request.args.get('year', today.year))
        valid_budget_period(month, year)
    except ValueError:
        return jsonify(error='Choose a valid month and year'), 400

    start = date(year, month, 1)
    end = date(year + (month == 12), month % 12 + 1, 1)
    income = Income.query.filter_by(user_id=user_id)
    expenses = Transaction.query.filter_by(user_id=user_id)

    def total(query, model):
        amount = expense_amount() if model is Transaction else model.amount
        return query.with_entities(db.func.sum(amount)).scalar() or ZERO_MONEY

    # AUDIT-R1: derived loan interest joins opening/month totals exactly
    # once (principal never enters); breakdowns fold it into the
    # 'Interest' / 'Loan' labels so they reconcile with the totals.
    paid_before, received_before = loan_interest_in_window(
        user_id, LoanRepayment.date, None, start)
    paid_month, received_month = loan_interest_in_window(
        user_id, LoanRepayment.date, start, end)
    opening = (total(income.filter(Income.date < start), Income) + _scalar_sum(received_before)
               - total(expenses.filter(Transaction.date < start), Transaction)
               - _scalar_sum(paid_before))
    month_income = income.filter(*month_bounds(Income.date, month, year))
    month_expenses = expenses.filter(*month_bounds(Transaction.date, month, year))
    received = total(month_income, Income) + _scalar_sum(received_month)
    spent = total(month_expenses, Transaction) + _scalar_sum(paid_month)

    def breakdown(query, column, amount, kind, derived_label):
        total_amount = db.func.sum(amount)
        rows = query.with_entities(column, total_amount).group_by(column).order_by(total_amount.desc(), column).all()
        result = [dict(label=label, amount=value) for label, value in rows]
        interest_total = (_scalar_sum(paid_month) if kind == 'expense'
                          else _scalar_sum(received_month))
        # AUDIT-R1 fix (user gate): each breakdown gets exactly ONE
        # derived label — sources/categories fold into 'Interest',
        # payment methods into 'Loan' — never both.
        if interest_total > 0:
            present = {row['label'] for row in result}
            if derived_label in present:
                for row in result:
                    if row['label'] == derived_label:
                        row['amount'] = (row['amount'] or ZERO_MONEY) + interest_total
            else:
                result.append(dict(label=derived_label, amount=interest_total))
        result.sort(key=lambda r: (-(r['amount'] or ZERO_MONEY), r['label'] or ''))
        return result

    # AUDIT-R3: account kinds for the per-visit savings mask.
    account_kinds = {a.id: a.kind for a in Account.query.filter_by(user_id=user_id).all()}
    recent = [
        dict(id=item.id, type='income', label=item.source, amount=item.amount, date=item.date.isoformat(),
             paymentMethod=item.payment_method, notes=item.notes,
             accountKind=account_kinds.get(item.account_id))
        for item in month_income.order_by(Income.date.desc(), Income.id.desc()).limit(8)
    ] + [
        dict(id=item.id, type='refund' if item.refund_of else 'expense',
             label=item.category, amount=(-item.amount if item.refund_of else item.amount),
             refundOf=item.refund_of, cardId=item.card_id, date=item.date.isoformat(),
             paymentMethod=item.payment_method, notes=item.notes,
             accountKind=account_kinds.get(item.account_id))
        for item in month_expenses.order_by(Transaction.date.desc(), Transaction.id.desc()).limit(8)
    ]
    # AUDIT-R1: derived interest rows surface in recent activity too
    # (principal never appears here).
    interest_recent = (db.session.query(LoanRepayment, Loan)
                       .join(Loan, Loan.id == LoanRepayment.loan_id)
                       .filter(LoanRepayment.user_id == user_id,
                               LoanRepayment.interest_amount > 0,
                               LoanRepayment.date >= start, LoanRepayment.date < end)
                       .order_by(LoanRepayment.date.desc(), LoanRepayment.id.desc()).all())
    for repayment, loan in interest_recent:
        recent.append(dict(
            id=repayment.id,
            type='interest_received' if loan.direction == 'lent' else 'interest_paid',
            label=loan.name, amount=repayment.interest_amount,
            date=repayment.date.isoformat(), paymentMethod=LOAN_METHOD,
            notes=f'Interest on {loan.name}',
            accountKind=account_kinds.get(repayment.account_id)))
    # Phase 2.3 remainder: signed balance-only adjustments surface in
    # recent activity (they never enter the totals above).
    from models import Adjustment
    for adj in (Adjustment.query.filter_by(user_id=user_id)
                .filter(Adjustment.date >= start, Adjustment.date < end)
                .order_by(Adjustment.date.desc(), Adjustment.id.desc()).limit(8).all()):
        recent.append(dict(
            id=adj.id, type='adjustment', label='Adjustment', amount=adj.amount,
            date=adj.date.isoformat(), paymentMethod=None, notes=adj.notes,
            accountKind=account_kinds.get(adj.account_id)))
    recent.sort(key=lambda item: (item['date'], item['id']), reverse=True)
    from position import current_position, movements
    return jsonify(position=current_position(user_id), cashFlow=movements(user_id, start, end, received, spent),
                   openingBalance=opening, income=received, totalIncome=opening + received, expenses=spent,
                   netBalance=opening + received - spent,
                   incomeSources=breakdown(month_income, Income.source, Income.amount, 'income', INTEREST_LABEL),
                   categories=breakdown(month_expenses, Transaction.category, expense_amount(), 'expense', INTEREST_LABEL),
                   paymentMethods=breakdown(month_expenses, Transaction.payment_method, expense_amount(), 'expense', LOAN_METHOD),
                   recent=recent[:8])


@api_bp.get('/incomes/<int:entry_id>', defaults={'is_income': True})
@api_bp.get('/transactions/<int:entry_id>', defaults={'is_income': False})
@jwt_required()
def entry_detail(entry_id, is_income):
    model = Income if is_income else Transaction
    item = model.query.filter_by(id=entry_id, user_id=get_jwt_identity()).first()
    if item is None:
        return jsonify(error='Transaction not found'), 404
    from taxonomy import subcategory_view, tags_for
    sub = subcategory_view(get_jwt_identity(), item.subcategory_id)
    return jsonify(
        id=item.id, accountId=item.account_id, date=item.date.isoformat(), amount=item.amount,
        paymentMethod=item.payment_method, notes=item.notes, otherSource=item.other_source,
        # Phase 2.2: taxonomy on detail payloads.
        subcategoryId=item.subcategory_id,
        subcategory=sub['name'] if sub else None,
        tags=tags_for(get_jwt_identity(), model, item.id),
        **({'source': item.source}
           if is_income else
           {'category': item.category, 'refundOf': item.refund_of, 'cardId': item.card_id}),
    )
