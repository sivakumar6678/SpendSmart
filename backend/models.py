from datetime import datetime, timezone, timedelta
import uuid
from extensions import db, bcrypt

class User(db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    full_name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(128), nullable=False)
    qualifications = db.Column(db.Text, nullable=True)
    gender = db.Column(db.String(10), nullable=True)
    profile_pic = db.Column(db.String(255), nullable=True)
    account_balance = db.Column(db.Numeric(18, 2), default=0)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    # Relationships
    transactions = db.relationship('Transaction', backref='user', lazy='dynamic')
    incomes = db.relationship('Income', backref='user', lazy='dynamic')
    budgets = db.relationship('Budget', backref='user', lazy='dynamic')
    saving_goals = db.relationship('SavingGoal', backref='user', lazy='dynamic')
    notifications = db.relationship('Notification', backref='user', lazy='dynamic')
    achievements = db.relationship('Achievement', backref='user', lazy='dynamic')

    def set_password(self, password):
        self.password_hash = bcrypt.generate_password_hash(password).decode('utf-8')

    def check_password(self, password):
        return bcrypt.check_password_hash(self.password_hash, password)

    def __repr__(self):
        return f'<User {self.username}>'


# Transaction Model (Note: Handles Expenses)
class Transaction(db.Model):
    __tablename__ = 'transactions'
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'), nullable=True, index=True)
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    category = db.Column(db.String(100), nullable=False)
    amount = db.Column(db.Numeric(18, 2), nullable=False)
    date = db.Column(db.Date, default=lambda: datetime.now(timezone.utc), nullable=False)
    payment_method = db.Column(db.String(50), nullable=False)
    notes = db.Column(db.String(255), nullable=True)
    other_source = db.Column(db.String(100), nullable=True)

    def __repr__(self):
        return f'<Transactions {self.category} - {self.amount}>'


# Income Model
class Income(db.Model):
    __tablename__ = 'incomes'
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'), nullable=True, index=True)
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    source = db.Column(db.String(100), nullable=False)
    amount = db.Column(db.Numeric(18, 2), nullable=False)
    date = db.Column(db.Date, default=lambda: datetime.now(timezone.utc), nullable=False)
    payment_method = db.Column(db.String(50), nullable=False)
    notes = db.Column(db.String(255), nullable=True)
    other_source = db.Column(db.String(100), nullable=True)

    def __repr__(self):
        return f'<Incomes {self.source} - {self.amount}>'


# Budget Model
class Budget(db.Model):
    __tablename__ = 'budgets'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    category = db.Column(db.String(100), nullable=True)  # NULL = total budget
    amount = db.Column(db.Numeric(18, 2), nullable=False)
    month = db.Column(db.Integer, nullable=False)
    year = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def __repr__(self):
        return f'<Budget {self.category or "Total"} - {self.amount}>'


# Saving Goal Model
class SavingGoal(db.Model):
    __tablename__ = 'saving_goals'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    target_amount = db.Column(db.Numeric(18, 2), nullable=False)
    current_amount = db.Column(db.Numeric(18, 2), default=0)
    target_date = db.Column(db.Date, nullable=False)
    completed = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def __repr__(self):
        return f'<SavingGoal {self.title} - {self.target_amount}>'


# Notification Model
class Notification(db.Model):
    __tablename__ = 'notifications'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    message = db.Column(db.String(500), nullable=False)
    type = db.Column(db.String(50), nullable=False, default='info')
    read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def __repr__(self):
        return f'<Notification {self.type} - {self.message[:30]}>'


# Achievement Model
class Achievement(db.Model):
    __tablename__ = 'achievements'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.String(500), nullable=False)
    badge_type = db.Column(db.String(50), nullable=False)
    date_earned = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def __repr__(self):
        return f'<Achievement {self.title}>'


# Password Reset Token Model
class PasswordResetToken(db.Model):
    __tablename__ = 'password_reset_tokens'
    id = db.Column(db.Integer, primary_key=True)
    token = db.Column(db.String(36), unique=True, nullable=False, default=lambda: str(uuid.uuid4()))
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    user = db.relationship('User', backref=db.backref('reset_tokens', lazy=True))
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    expires_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc) + timedelta(hours=1))

    def is_valid(self):
        return datetime.now(timezone.utc) < self.expires_at.replace(tzinfo=self.expires_at.tzinfo or timezone.utc)

    def __repr__(self):
        return f'<PasswordResetToken for User ID {self.user_id}>'


class Account(db.Model):
    __tablename__ = 'accounts'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    name = db.Column(db.String(80), nullable=False)
    kind = db.Column(db.String(16), nullable=False)
    opening_balance = db.Column(db.Numeric(18, 2), nullable=False)


class AccountTransfer(db.Model):
    __tablename__ = 'account_transfers'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    from_account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'), nullable=False)
    to_account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'), nullable=False)
    amount = db.Column(db.Numeric(18, 2), nullable=False)
    date = db.Column(db.Date, nullable=False)


class Schedule(db.Model):
    __tablename__ = 'schedules'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    title = db.Column(db.String(100), nullable=False)
    kind = db.Column(db.String(10), nullable=False)
    amount = db.Column(db.Numeric(18, 2), nullable=False)
    label = db.Column(db.String(100), nullable=False)
    payment_method = db.Column(db.String(50), nullable=False)
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'))
    frequency = db.Column(db.String(10), nullable=False)
    anchor_date = db.Column(db.Date, nullable=False)
    next_due = db.Column(db.Date, nullable=False)
    active = db.Column(db.Boolean, nullable=False, default=True)


class ScheduleOccurrence(db.Model):
    __tablename__ = 'schedule_occurrences'
    id = db.Column(db.Integer, primary_key=True)
    schedule_id = db.Column(db.Integer, db.ForeignKey('schedules.id'), nullable=False)
    due_date = db.Column(db.Date, nullable=False)
    action = db.Column(db.String(10), nullable=False)
    __table_args__ = (db.UniqueConstraint('schedule_id', 'due_date', name='uq_schedule_due'),)

class RevokedSession(db.Model):
    __tablename__ = 'revoked_sessions'
    jti = db.Column(db.String(36), primary_key=True)
    expires_at = db.Column(db.BigInteger, nullable=False)
