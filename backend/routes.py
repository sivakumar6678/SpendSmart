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
from accounts import owned_account_id
from money import finite_amount, positive_amount, nonnegative_amount
from datetime import date, datetime, timedelta
from collections import defaultdict
from hashlib import sha256
import os
from extensions import db, jwt
from models import RevokedSession, User, Transaction, Income, Budget, SavingGoal, Notification, Achievement, PasswordResetToken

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


def apply_pagination(query):
    limit = request.args.get('limit')
    offset = request.args.get('offset')
    if limit is None and offset is None:
        return query
    try:
        page_size = int(limit) if limit is not None else 100
        start = int(offset) if offset is not None else 0
        if not 1 <= page_size <= 100 or not 0 <= start <= 10_000_000:
            raise ValueError
    except ValueError as error:
        raise ValueError("Use a limit between 1 and 100 and a valid offset") from error
    return query.limit(page_size).offset(start)


def valid_budget_period(month, year):
    if type(month) is not int or type(year) is not int or not 1 <= month <= 12 or not 1 <= year <= 9998:
        raise ValueError("Invalid budget period")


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

    # Calculate all-time income and expenses for accurate balance
    total_income = db.session.query(db.func.sum(Income.amount)).filter(
        Income.user_id == user.id
    ).scalar() or 0

    total_expenses = db.session.query(db.func.sum(Transaction.amount)).filter(
        Transaction.user_id == user.id
    ).scalar() or 0

    # Also calculate monthly for reference
    total_monthly_income = db.session.query(db.func.sum(Income.amount)).filter(
        Income.user_id == user.id,
        *month_bounds(Income.date, current_month, current_year)
    ).scalar() or 0

    total_monthly_expenses = db.session.query(db.func.sum(Transaction.amount)).filter(
        Transaction.user_id == user.id,
        *month_bounds(Transaction.date, current_month, current_year)
    ).scalar() or 0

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

        # Create a new income entry and associate it with the user_id
        income_entry = Income(
            account_id=owned_account_id(user_id, data.get('accountId')),
            user_id=user_id,  # Use the user_id from the JWT token
            source=data['source'],
            amount=amount,
            date=date_received,
            payment_method=data.get('paymentMethod', 'Bank Transfer'),
            notes=data.get('notes', ''),
            other_source=data.get('otherSource', '')
        )

        # Add the income entry to the database and commit the transaction
        db.session.add(income_entry)
        db.session.commit()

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
        # Calculate total monthly income
        today = datetime.today()
        first_day_of_month = today.replace(day=1)
        
        total_income = db.session.query(db.func.sum(Income.amount)).filter(
            Income.user_id == user_id,
            Income.date >= first_day_of_month
        ).scalar() or 0  # Default to 0.0 if no income for the month

        # Calculate all-time total income
        all_time_income = db.session.query(db.func.sum(Income.amount)).filter(
            Income.user_id == user_id
        ).scalar() or 0

        # Get all income entries
        recent_income = Income.query.filter(Income.user_id == user_id).order_by(Income.date.desc()).all()

        # Prepare the response data
        recent_income_data = [{
            'id': income.id,
            'accountId': income.account_id,
            'source': income.source,
            'amount': income.amount,
            'date': income.date.strftime('%Y-%m-%d'),
            'paymentMethod': income.payment_method,
            'notes': income.notes,
            'otherSource': income.other_source
        } for income in recent_income]

        return jsonify({
            'totalMonthlyIncome': total_income,
            'totalIncome': all_time_income,
            'recentIncome': recent_income_data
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

        # Create a new expense entry associated with the authenticated user
        expense_entry = Transaction(
            account_id=owned_account_id(user_id, data.get('accountId')),
            user_id=user_id,  # Use the user_id from the JWT token
            category=data['category'],
            amount=amount,
            date=date_spent,
            payment_method=data['paymentMethod'],
            notes=data.get('notes', ''),
            other_source=data.get('otherSource', '')
        )

        # Add the expense entry to the database and commit the transaction
        db.session.add(expense_entry)
        db.session.commit()

        # Return success response with the added expense data
        return jsonify({'message': 'Expense added successfully!', 'data': data}), 200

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
        # Calculate total monthly expenses
        today = datetime.today()
        first_day_of_month = today.replace(day=1)
        
        total_expenses = db.session.query(db.func.sum(Transaction.amount)).filter(
            Transaction.user_id == user_id,
            Transaction.date >= first_day_of_month
        ).scalar() or 0  # Default to 0.0 if no expenses for the month

        # Calculate all-time total expenses
        all_time_expenses = db.session.query(db.func.sum(Transaction.amount)).filter(
            Transaction.user_id == user_id
        ).scalar() or 0

        # Get all expense entries
        recent_expenses = Transaction.query.filter(
            Transaction.user_id == user_id
        ).order_by(Transaction.date.desc()).all()

        # Prepare the response data
        recent_expense_data = [{
            'id': expense.id,
            'accountId': expense.account_id,
            'category': expense.category,
            'amount': expense.amount,
            'paymentMethod': expense.payment_method,
            'notes': expense.notes,
            'otherSource': expense.other_source,
            'date': expense.date.strftime('%Y-%m-%d')
        } for expense in recent_expenses]

        return jsonify({
            'totalMonthlyExpenses': total_expenses,
            'totalExpenses': all_time_expenses,
            'recentExpenses': recent_expense_data
        }), 200
    except Exception:
        current_app.logger.exception('Database read failed')
        return jsonify(error='Could not load the requested data'), 500


# =============================================
# BUDGET ROUTES
# =============================================

def create_notification(user_id, message, notification_type='info'):
    """Helper to create a notification."""
    notification = Notification(
        user_id=user_id,
        message=message,
        type=notification_type
    )
    db.session.add(notification)


@api_bp.route('/budgets', methods=['GET'])
@jwt_required()
def get_budgets():
    user_id = get_jwt_identity()
    budgets = Budget.query.filter_by(user_id=user_id).all()
    return jsonify({
        'budgets': [{
            'id': b.id,
            'category': b.category or '',
            'amount': b.amount,
            'month': b.month,
            'year': b.year
        } for b in budgets]
    }), 200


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
        category = data.get('category', '').strip()
        month = data.get('month', datetime.now().month)
        year = data.get('year', datetime.now().year)
        valid_budget_period(month, year)
        existing = Budget.query.filter(Budget.user_id == user_id, Budget.month == month,
                                       Budget.year == year,
                                       db.func.lower(db.func.trim(db.func.coalesce(Budget.category, ''))) == category.lower()).with_for_update().first()
        if existing:
            db.session.rollback()
            return jsonify(error='A budget already exists for this category and month. Edit it instead.'), 409
        budget = Budget(
            user_id=user_id,
            category=category,
            amount=positive_amount(data['amount']),
            month=data.get('month', datetime.now().month),
            year=data.get('year', datetime.now().year)
        )
        valid_budget_period(budget.month, budget.year)
        db.session.add(budget)

        create_notification(user_id, f"Budget created: ₹{budget.amount} for {budget.category or 'Total'}", 'budget_created')
        db.session.commit()

        return jsonify({
            'id': budget.id,
            'category': budget.category or '',
            'amount': budget.amount,
            'month': budget.month,
            'year': budget.year
        }), 201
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
        category = data.get('category', budget.category or '').strip()
        month = data.get('month', budget.month)
        year = data.get('year', budget.year)
        valid_budget_period(month, year)
        existing = Budget.query.filter(Budget.user_id == user_id, Budget.month == month,
                                       Budget.year == year,
                                       db.func.lower(db.func.trim(db.func.coalesce(Budget.category, ''))) == category.lower()).filter(Budget.id != budget.id).with_for_update().first()
        if existing:
            db.session.rollback()
            return jsonify(error='A budget already exists for this category and month. Edit it instead.'), 409
        budget.category = category
        budget.amount = positive_amount(data.get('amount', budget.amount))
        budget.month = data.get('month', budget.month)
        budget.year = data.get('year', budget.year)
        valid_budget_period(budget.month, budget.year)
        db.session.commit()

        return jsonify({
            'id': budget.id,
            'category': budget.category or '',
            'amount': budget.amount,
            'month': budget.month,
            'year': budget.year
        }), 200
    except (ValueError, TypeError):
        db.session.rollback()
        return jsonify(error='Enter valid amounts, dates and periods'), 400
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Database operation failed')
        return jsonify(error='Could not complete the request'), 500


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

    analysis = []
    for budget in budgets:
        # Calculate spending for this category
        query = db.session.query(db.func.sum(Transaction.amount)).filter(
            Transaction.user_id == user_id,
            *month_bounds(Transaction.date, current_month, current_year)
        )
        if budget.category:
            query = query.filter(Transaction.category == budget.category)

        spent = query.scalar() or 0
        remaining = budget.amount - spent
        percentage = (spent / budget.amount * 100) if budget.amount > 0 else 0

        analysis.append({
            'category': budget.category or 'Total',
            'budgeted': budget.amount,
            'spent': spent,
            'remaining': remaining,
            'percentage': round(percentage, 1)
        })

        if refresh_notifications and percentage >= 90:
            limit_reached = percentage >= 100
            kind = 'budget_exceeded' if limit_reached else 'budget_warning'
            status = 'reached its limit' if limit_reached else 'is at least 90% used'
            message = f"{budget.category or 'Total'} budget for {current_year}-{current_month:02d} {status}."
            existing = Notification.query.filter_by(user_id=user_id, type=kind, message=message).with_for_update().first()
            if existing is None:
                create_notification(user_id, message, kind)

    if refresh_notifications:
        db.session.commit()

    return jsonify({'budget_analysis': analysis}), 200


# =============================================
# SAVING GOALS ROUTES
# =============================================

@api_bp.route('/saving-goals', methods=['GET'])
@jwt_required()
def get_saving_goals():
    user_id = get_jwt_identity()
    goals = SavingGoal.query.filter_by(user_id=user_id).order_by(SavingGoal.created_at.desc()).all()
    return jsonify({
        'saving_goals': [{
            'id': g.id,
            'title': g.title,
            'target_amount': g.target_amount,
            'current_amount': g.current_amount,
            'target_date': g.target_date.strftime('%Y-%m-%d'),
            'completed': g.completed
        } for g in goals]
    }), 200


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
        goal = SavingGoal(
            user_id=user_id,
            title=data['title'],
            target_amount=positive_amount(data['target_amount']),
            current_amount=nonnegative_amount(data.get('current_amount', 0)),
            target_date=datetime.strptime(data['target_date'], '%Y-%m-%d').date(),
            completed=False
        )
        goal.completed = goal.current_amount >= goal.target_amount
        db.session.add(goal)

        create_notification(user_id, f"🎯 New saving goal created: {goal.title} - ₹{goal.target_amount}", 'goal_created')
        db.session.commit()

        return jsonify({
            'id': goal.id,
            'title': goal.title,
            'target_amount': goal.target_amount,
            'current_amount': goal.current_amount,
            'target_date': goal.target_date.strftime('%Y-%m-%d'),
            'completed': goal.completed
        }), 201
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
        goal.title = data.get('title', goal.title)
        goal.target_amount = positive_amount(data.get('target_amount', goal.target_amount))
        goal.current_amount = nonnegative_amount(data.get('current_amount', goal.current_amount))
        if data.get('target_date'):
            goal.target_date = datetime.strptime(data['target_date'], '%Y-%m-%d').date()

        was_completed = goal.completed
        goal.completed = goal.current_amount >= goal.target_amount
        if goal.completed and not was_completed:
            message = f"You reached your saving goal: {goal.title}!"
            if not Notification.query.filter_by(user_id=user_id, message=message, type='goal_completed').first():
                create_notification(user_id, message, 'goal_completed')

        db.session.commit()

        return jsonify({
            'id': goal.id,
            'title': goal.title,
            'target_amount': goal.target_amount,
            'current_amount': goal.current_amount,
            'target_date': goal.target_date.strftime('%Y-%m-%d'),
            'completed': goal.completed
        }), 200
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


# =============================================
# NOTIFICATION ROUTES
# =============================================

@api_bp.route('/notifications', methods=['GET'])
@jwt_required()
def get_notifications():
    user_id = get_jwt_identity()
    notifications = Notification.query.filter_by(user_id=user_id).order_by(
        Notification.created_at.desc()
    ).limit(50).all()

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
                query = db.session.query(db.func.sum(Transaction.amount)).filter(
                    Transaction.user_id == user_id,
                    *month_bounds(Transaction.date, current_month, current_year)
                )
                if budget.category:
                    query = query.filter(Transaction.category == budget.category)
                spent = query.scalar() or 0
                if spent > budget.amount:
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

    # 3. Perfect Month - income > expenses
    if 'perfect_month' not in existing_badges:
        total_income = db.session.query(db.func.sum(Income.amount)).filter(
            Income.user_id == user_id,
            *month_bounds(Income.date, current_month, current_year)
        ).scalar() or 0

        total_expenses = db.session.query(db.func.sum(Transaction.amount)).filter(
            Transaction.user_id == user_id,
            *month_bounds(Transaction.date, current_month, current_year)
        ).scalar() or 0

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
    """Award an achievement and create a notification."""
    achievement = Achievement(
        user_id=user_id,
        title=title,
        description=description,
        badge_type=badge_type
    )
    db.session.add(achievement)
    create_notification(user_id, f"🏆 Achievement unlocked: {title}!", 'achievement')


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

    # Calculate totals
    total_income = db.session.query(db.func.sum(Income.amount)).filter(
        Income.user_id == user_id,
        *month_bounds(Income.date, current_month, current_year)
    ).scalar() or 0

    total_expenses = db.session.query(db.func.sum(Transaction.amount)).filter(
        Transaction.user_id == user_id,
        *month_bounds(Transaction.date, current_month, current_year)
    ).scalar() or 0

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

    # 2. Top expense category
    top_category = db.session.query(
        Transaction.category,
        db.func.sum(Transaction.amount).label('total')
    ).filter(
        Transaction.user_id == user_id,
        *month_bounds(Transaction.date, current_month, current_year)
    ).group_by(Transaction.category).order_by(db.desc('total')).first()

    if top_category:
        category_percentage = (top_category.total / total_expenses * 100) if total_expenses > 0 else 0
        insights.append({
            'type': 'information',
            'title': f'Top Spending: {top_category.category}',
            'description': f'{top_category.category} is your highest expense category at ₹{top_category.total:.2f} ({category_percentage:.1f}% of total expenses).'
        })

    # 3. Monthly comparison with previous month
    prev_month = current_month - 1 if current_month > 1 else 12
    prev_year = current_year if current_month > 1 else current_year - 1

    prev_expenses = db.session.query(db.func.sum(Transaction.amount)).filter(
        Transaction.user_id == user_id,
        *month_bounds(Transaction.date, prev_month, prev_year)
    ).scalar() or 0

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
        on_track = sum(1 for b in budgets if _get_budget_spent(user_id, b, current_month, current_year) <= b.amount)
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


def _get_budget_spent(user_id, budget, month, year):
    query = db.session.query(db.func.sum(Transaction.amount)).filter(
        Transaction.user_id == user_id,
        *month_bounds(Transaction.date, month, year)
    )
    if budget.category:
        query = query.filter(Transaction.category == budget.category)
    return query.scalar() or 0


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
        db.func.sum(Transaction.amount).label('total'),
        db.func.count(Transaction.id).label('count')
    ).filter(
        Transaction.user_id == user_id,
        *month_bounds(Transaction.date, current_month, current_year)
    ).group_by(Transaction.payment_method).all()

    total_spent = sum(r.total for r in results) if results else 0

    analysis = [{
        'method': r.payment_method,
        'total': r.total,
        'count': r.count,
        'percentage': round((r.total / total_spent * 100) if total_spent > 0 else 0, 1)
    } for r in results]

    return jsonify({'payment_method_analysis': analysis}), 200


# =============================================
# TRANSACTION UPDATE/DELETE ROUTES
# =============================================

@api_bp.route('/transactions/<int:transaction_id>', methods=['PUT'])
@jwt_required()
def update_transaction(transaction_id):
    user_id = get_jwt_identity()
    transaction = Transaction.query.filter_by(id=transaction_id, user_id=user_id).first()

    if not transaction:
        return jsonify({'error': 'Transaction not found'}), 404

    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error="Expected a JSON object"), 400
    try:
        transaction.category = data.get('category', transaction.category)
        if 'accountId' in data:
            transaction.account_id = owned_account_id(user_id, data['accountId'])
        transaction.amount = positive_amount(data.get('amount', transaction.amount))
        if data.get('date'):
            transaction.date = datetime.strptime(data['date'], '%Y-%m-%d').date()
        transaction.payment_method = data.get('paymentMethod', data.get('payment_method', transaction.payment_method))
        transaction.notes = data.get('notes', transaction.notes)
        transaction.other_source = data.get('otherSource', transaction.other_source)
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
    transaction = Transaction.query.filter_by(id=transaction_id, user_id=user_id).first()

    if not transaction:
        return jsonify({'error': 'Transaction not found'}), 404

    try:
        db.session.delete(transaction)
        db.session.commit()
        return jsonify({'message': 'Transaction deleted successfully'}), 200
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Database operation failed')
        return jsonify(error='Could not complete the request'), 500


@api_bp.route('/transactions/filter', methods=['GET'])
@jwt_required()
def filter_transactions():
    user_id = get_jwt_identity()

    query = Transaction.query.filter_by(user_id=user_id)

    try:
        if request.args.get('start_date'):
            query = query.filter(Transaction.date >= datetime.strptime(request.args['start_date'], '%Y-%m-%d').date())
        if request.args.get('end_date'):
            query = query.filter(Transaction.date <= datetime.strptime(request.args['end_date'], '%Y-%m-%d').date())
        if request.args.get('min_amount'):
            query = query.filter(Transaction.amount >= finite_amount(request.args['min_amount']))
        if request.args.get('max_amount'):
            query = query.filter(Transaction.amount <= finite_amount(request.args['max_amount']))
    except ValueError:
        return jsonify({'error': 'Enter valid dates and amounts for the filters'}), 400
    if request.args.get('category'):
        query = query.filter(Transaction.category == request.args['category'])
    if request.args.get('payment_method'):
        query = query.filter(Transaction.payment_method == request.args['payment_method'])

    try:
        transactions = apply_pagination(query.order_by(Transaction.date.desc(), Transaction.id.desc())).all()
    except ValueError as error:
        return jsonify(error=str(error)), 400

    return jsonify({
        'transactions': [{
            'id': t.id,
            'accountId': t.account_id,
            'category': t.category,
            'amount': t.amount,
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
    try:
        income.source = data.get('source', income.source)
        if 'accountId' in data:
            income.account_id = owned_account_id(user_id, data['accountId'])
        income.amount = positive_amount(data.get('amount', income.amount))
        if data.get('date'):
            income.date = datetime.strptime(data['date'], '%Y-%m-%d').date()
        income.payment_method = data.get('paymentMethod', data.get('payment_method', income.payment_method))
        income.notes = data.get('notes', income.notes)
        income.other_source = data.get('otherSource', income.other_source)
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

    try:
        db.session.delete(income)
        db.session.commit()
        return jsonify({'message': 'Income deleted successfully'}), 200
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Database operation failed')
        return jsonify(error='Could not complete the request'), 500


@api_bp.route('/incomes/filter', methods=['GET'])
@jwt_required()
def filter_incomes():
    user_id = get_jwt_identity()

    query = Income.query.filter_by(user_id=user_id)

    try:
        if request.args.get('start_date'):
            query = query.filter(Income.date >= datetime.strptime(request.args['start_date'], '%Y-%m-%d').date())
        if request.args.get('end_date'):
            query = query.filter(Income.date <= datetime.strptime(request.args['end_date'], '%Y-%m-%d').date())
        if request.args.get('min_amount'):
            query = query.filter(Income.amount >= finite_amount(request.args['min_amount']))
        if request.args.get('max_amount'):
            query = query.filter(Income.amount <= finite_amount(request.args['max_amount']))
    except ValueError:
        return jsonify({'error': 'Enter valid dates and amounts for the filters'}), 400
    if request.args.get('source'):
        query = query.filter(Income.source == request.args['source'])
    if request.args.get('payment_method'):
        query = query.filter(Income.payment_method == request.args['payment_method'])

    try:
        incomes = apply_pagination(query.order_by(Income.date.desc(), Income.id.desc())).all()
    except ValueError as error:
        return jsonify(error=str(error)), 400

    return jsonify({
        'incomes': [{
            'id': i.id,
            'accountId': i.account_id,
            'source': i.source,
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
    income = Income.query.filter_by(user_id=user_id)
    expenses = Transaction.query.filter_by(user_id=user_id)

    def total(query, model):
        return query.with_entities(db.func.sum(model.amount)).scalar() or 0

    opening = total(income.filter(Income.date < start), Income) - total(expenses.filter(Transaction.date < start), Transaction)
    month_income = income.filter(*month_bounds(Income.date, month, year))
    month_expenses = expenses.filter(*month_bounds(Transaction.date, month, year))
    received = total(month_income, Income)
    spent = total(month_expenses, Transaction)

    def breakdown(query, column, amount):
        total_amount = db.func.sum(amount)
        rows = query.with_entities(column, total_amount).group_by(column).order_by(total_amount.desc(), column).all()
        return [dict(label=label, amount=value) for label, value in rows]

    recent = [
        dict(id=item.id, type='income', label=item.source, amount=item.amount, date=item.date.isoformat(),
             paymentMethod=item.payment_method, notes=item.notes)
        for item in month_income.order_by(Income.date.desc(), Income.id.desc()).limit(8)
    ] + [
        dict(id=item.id, type='expense', label=item.category, amount=item.amount, date=item.date.isoformat(),
             paymentMethod=item.payment_method, notes=item.notes)
        for item in month_expenses.order_by(Transaction.date.desc(), Transaction.id.desc()).limit(8)
    ]
    recent.sort(key=lambda item: (item['date'], item['id']), reverse=True)
    return jsonify(openingBalance=opening, income=received, totalIncome=opening + received, expenses=spent,
                   netBalance=opening + received - spent,
                   incomeSources=breakdown(month_income, Income.source, Income.amount),
                   categories=breakdown(month_expenses, Transaction.category, Transaction.amount),
                   paymentMethods=breakdown(month_expenses, Transaction.payment_method, Transaction.amount),
                   recent=recent[:8])


@api_bp.get('/incomes/<int:entry_id>', defaults={'is_income': True})
@api_bp.get('/transactions/<int:entry_id>', defaults={'is_income': False})
@jwt_required()
def entry_detail(entry_id, is_income):
    model = Income if is_income else Transaction
    item = model.query.filter_by(id=entry_id, user_id=get_jwt_identity()).first()
    if item is None:
        return jsonify(error='Transaction not found'), 404
    return jsonify(
        id=item.id, accountId=item.account_id, date=item.date.isoformat(), amount=item.amount,
        paymentMethod=item.payment_method, notes=item.notes, otherSource=item.other_source,
        **({'source': item.source} if is_income else {'category': item.category}),
    )
