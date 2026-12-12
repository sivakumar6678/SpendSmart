from decimal import Decimal

from flask import Flask, jsonify
from flask.json.provider import DefaultJSONProvider
from flask_cors import CORS
from config import Config
from extensions import db, migrate, bcrypt, jwt
from routes import api_bp
from accounts import accounts_bp
from allocations import allocations_bp
from analytics import analytics_bp
from entry_changes import entry_changes_bp
from history import history_bp
from planning import planning_bp
from schedules import schedules_bp
from auth_limits import register_auth_limits
from validation import register_validation
# Import models so that they are registered with SQLAlchemy
from models import (AllocationTemplate, AllocationTemplateRule, CreditCard, CreditCardPayment,
                    IncomeAllocation, IncomeAllocationLine, Loan, LoanRepayment, PlannedExpense,
                    SavingsPocket, User, Transaction, Income, PasswordResetToken, Budget, SavingGoal,
                    Notification, Achievement)

class SpendSmartJSONProvider(DefaultJSONProvider):
    @staticmethod
    def default(value):
        if isinstance(value, Decimal):
            # Checkpoint 1C.1: money crosses the API as an exact decimal
            # string with two fraction digits, never as a binary float.
            return format(value, '.2f')
        return DefaultJSONProvider.default(value)


def create_app(overrides=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if overrides:
        app.config.update(overrides)
    if not app.config['JWT_SECRET_KEY']:
        raise RuntimeError("Set JWT_SECRET_KEY before starting SpendSmart")
    app.json = SpendSmartJSONProvider(app)

    # Initialize Extensions
    db.init_app(app)
    migrate.init_app(app, db)
    bcrypt.init_app(app)
    jwt.init_app(app)

    @jwt.token_verification_failed_loader
    def invalid_session(_header, _payload):
        return jsonify(error="Session expired. Sign in again."), 401

    @jwt.invalid_token_loader
    def invalid_token(_reason):
        return jsonify(error="Invalid session. Sign in again."), 401
    
    # Enable CORS
    CORS(app, resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}}, supports_credentials=True)

    @app.after_request
    def set_response_headers(response):
        response.headers.setdefault('X-Content-Type-Options', 'nosniff')
        if response.mimetype == 'application/json':
            response.headers.setdefault('Cache-Control', 'no-store')
        return response

    @app.errorhandler(500)
    def internal_error(_error):
        db.session.rollback()
        return jsonify(error="Unexpected server error"), 500

    # Register Blueprints
    app.register_blueprint(api_bp, url_prefix='/api')
    app.register_blueprint(accounts_bp, url_prefix='/api')
    app.register_blueprint(allocations_bp, url_prefix='/api')
    app.register_blueprint(analytics_bp, url_prefix='/api')
    app.register_blueprint(entry_changes_bp, url_prefix='/api')
    app.register_blueprint(history_bp, url_prefix='/api')
    app.register_blueprint(planning_bp, url_prefix='/api')
    app.register_blueprint(schedules_bp, url_prefix='/api')
    register_auth_limits(app)
    register_validation(app)

    return app

app = create_app()

if __name__ == '__main__':
    app.run()
