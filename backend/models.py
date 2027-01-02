from datetime import date, datetime, timezone, timedelta
from sqlalchemy import event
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


# Phase 2.2: owned category taxonomy. Categories are per-user entities
# (kind expense|income); subcategories are child categories (parent_id).
# Transactions/incomes keep a DENORMALIZED category/source string synced
# from the entity name so every existing aggregate (budgets, analytics,
# overview) keeps working unchanged, plus subcategory_id for drill-down.
class Category(db.Model):
    __tablename__ = 'categories'
    __table_args__ = (
        db.UniqueConstraint('user_id', 'kind', 'parent_id', 'name',
                            name='uq_category_user_kind_parent_name'),
    )
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    kind = db.Column(db.String(10), nullable=False)  # expense | income
    parent_id = db.Column(db.Integer, db.ForeignKey('categories.id', ondelete='CASCADE'),
                          nullable=True, index=True)
    name = db.Column(db.String(100), nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


class Tag(db.Model):
    __tablename__ = 'tags'
    __table_args__ = (
        db.UniqueConstraint('user_id', 'name', name='uq_tag_user_name'),
    )
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    name = db.Column(db.String(50), nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


class TransactionTag(db.Model):
    __tablename__ = 'transaction_tags'
    __table_args__ = (
        db.UniqueConstraint('transaction_id', 'tag_id', name='uq_transaction_tag'),
    )
    transaction_id = db.Column(db.Integer, db.ForeignKey('transactions.id', ondelete='CASCADE'),
                               primary_key=True)
    tag_id = db.Column(db.Integer, db.ForeignKey('tags.id', ondelete='CASCADE'), primary_key=True)


class IncomeTag(db.Model):
    __tablename__ = 'income_tags'
    __table_args__ = (
        db.UniqueConstraint('income_id', 'tag_id', name='uq_income_tag'),
    )
    income_id = db.Column(db.Integer, db.ForeignKey('incomes.id', ondelete='CASCADE'),
                          primary_key=True)
    tag_id = db.Column(db.Integer, db.ForeignKey('tags.id', ondelete='CASCADE'), primary_key=True)


# Phase 2.3 remainder (user decision 2026-12-12): an adjustment is a
# signed balance-only correction on one account. It moves the derived
# account balance but NEVER enters income/expense totals, budgets or
# analytics (same class as transfers/principal per Module 01 safeguards).
class Adjustment(db.Model):
    __tablename__ = 'adjustments'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'), nullable=True, index=True)
    amount = db.Column(db.Numeric(18, 2), nullable=False)  # signed; nonzero
    date = db.Column(db.Date, nullable=False, index=True)
    notes = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


# Transaction Model (Note: Handles Expenses)
class Transaction(db.Model):
    __tablename__ = 'transactions'
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'), nullable=True, index=True)
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    # Checkpoint 2.3: non-null marks this expense as a refund of another
    # expense (same user). Amount stays positive; spending aggregates
    # subtract linked refunds. A refund cannot itself be refunded.
    refund_of = db.Column(db.Integer, db.ForeignKey('transactions.id'), nullable=True, index=True)
    # Checkpoint 2.5: non-null means the purchase was charged to a credit
    # card (liability), not paid from an account. Such rows have no
    # account_id; settlements are CreditCardPayment rows, never expenses.
    card_id = db.Column(db.Integer, db.ForeignKey('credit_cards.id'), nullable=True, index=True)
    loan_fee_id = db.Column(db.Integer, db.ForeignKey('loans.id'), nullable=True)
    # Phase 2.2: subcategory (child Category of the expense category).
    # `category` stays the denormalized parent name for aggregates.
    subcategory_id = db.Column(db.Integer, db.ForeignKey('categories.id', ondelete='SET NULL'),
                               nullable=True, index=True)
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
    # Phase 2.2: subcategory of the source category; `source` stays
    # the denormalized parent name for aggregates.
    subcategory_id = db.Column(db.Integer, db.ForeignKey('categories.id', ondelete='SET NULL'),
                               nullable=True, index=True)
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
    # Checkpoint 3.2: rollover support. `amount` stays the *own* envelope
    # (entered/allocated). `carried_from_previous` records money explicitly
    # carried forward from the previous same-scope window (unused portion
    # only). Effective limit for a window is amount + carried_from_previous;
    # carrying reduces the source budget so nothing double-counts.
    # Phase 3 remainder (user decision 2026-12-12): generalized windows —
    # period_kind monthly|weekly|daily|custom|salary|event with explicit
    # [period_start, period_end); month/year remain the monthly anchor.
    # Subcategory/wallet scopes via subcategory_id/account_id (nullable).
    # Checkpoint 1C.2 originally enforced monthly uniqueness at the DB
    # level. Phase 3 widened scopes include NULL subcategory/account/
    # period_start values, which SQL unique indexes treat as distinct —
    # so the widened key CANNOT be a plain DB unique (verified by the
    # user gate: duplicate monthly rows with NULL scopes slipped past).
    # Enforcement is the user-row-locked app pre-check in
    # add_budget/update_budget/rollover (serialized per user); the old
    # constraint name is retained for the index objects the migration
    # creates/drops. See TEST_REPORT Phase 3 fix pass.
    __table_args__ = (
        db.Index('ix_budget_scope_identity', 'user_id', 'category_key',
                 'subcategory_id', 'account_id', 'period_kind', 'period_start'),
    )
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    category = db.Column(db.String(100), nullable=True)  # NULL = total budget
    subcategory_id = db.Column(db.Integer, db.ForeignKey('categories.id', ondelete='SET NULL'),
                               nullable=True, index=True)
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id', ondelete='SET NULL'),
                           nullable=True, index=True)
    period_kind = db.Column(db.String(12), nullable=False, default='monthly')
    period_start = db.Column(db.Date, nullable=True, index=True)
    period_end = db.Column(db.Date, nullable=True)  # exclusive
    event_label = db.Column(db.String(120), nullable=True)
    salary_day = db.Column(db.Integer, nullable=True)  # salary anchor day 1..28
    # MySQL: STORED (migration adds it that way). SQLite cannot ADD a
    # STORED column and autogenerate would emit STORED, so the model
    # declares a VIRTUAL computed column; the unique constraint below
    # enforces identically on both dialects.
    category_key = db.Column(
        db.String(100),
        db.Computed("lower(trim(coalesce(category, '')))", persisted=False),
        nullable=False,
    )
    amount = db.Column(db.Numeric(18, 2), nullable=False)
    carried_from_previous = db.Column(db.Numeric(18, 2), nullable=False, default=0)
    month = db.Column(db.Integer, nullable=False)
    year = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def __repr__(self):
        return f'<Budget {self.category or "Total"} - {self.amount}>'


@event.listens_for(Budget, 'before_insert')
@event.listens_for(Budget, 'before_update')
def _normalize_monthly_budget_window(mapper, connection, target):
    """Keep legacy monthly constructions windowed.

    Allocation-created and direct ORM budgets supply only month/year.
    Materialize their monthly [start, end) window before persistence so
    scope lookups and the widened unique key work consistently. Explicit
    non-monthly windows are left untouched."""
    if (target.period_kind or 'monthly') != 'monthly':
        return
    if target.month is None or target.year is None:
        return
    start = date(target.year, target.month, 1)
    target.period_start = start
    target.period_end = date(
        target.year + (target.month == 12), target.month % 12 + 1, 1)


# Saving Goal Model
class SavingGoal(db.Model):
    __tablename__ = 'saving_goals'
    # Checkpoint 3.3: priority (1 highest .. 5 lowest), optional linked
    # savings pocket (allocation contributions then also raise that
    # pocket's reservation so goal progress and reserved money agree),
    # and goal kind: 'goal' | 'emergency_fund' (dedicated emergency fund
    # with the coverage calculator in routes.py). Monthly contribution
    # plans are derived (remaining / whole months to deadline), never
    # stored, so they cannot drift from target/current/date.
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    target_amount = db.Column(db.Numeric(18, 2), nullable=False)
    current_amount = db.Column(db.Numeric(18, 2), default=0)
    target_date = db.Column(db.Date, nullable=False)
    priority = db.Column(db.Integer, nullable=False, default=3)
    pocket_id = db.Column(db.Integer, db.ForeignKey('savings_pockets.id', ondelete='SET NULL'),
                          nullable=True, index=True)
    # Phase 3 remainder (user decision 2026-12-12): optional direct
    # account link (mutually exclusive with pocket_id at the API layer;
    # pocket implies its account). Allocation contributions to an
    # account-linked goal are capacity-checked against that account.
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id', ondelete='SET NULL'),
                           nullable=True, index=True)
    kind = db.Column(db.String(20), nullable=False, default='goal')
    completed = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def __repr__(self):
        return f'<SavingGoal {self.title} - {self.target_amount}>'


# Notification Model
class Notification(db.Model):
    __tablename__ = 'notifications'
    # Checkpoint 1C.2: dedupe_key is NULL for repeatable event notifications
    # (e.g. goal_created) and set only for singleton alerts the code already
    # dedupes by existence check (budget limit warnings, goal completion).
    # NULL keys never conflict, so legitimate repeats stay allowed.
    __table_args__ = (
        db.UniqueConstraint('user_id', 'dedupe_key', name='uq_notification_user_dedupe'),
    )
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    message = db.Column(db.String(500), nullable=False)
    type = db.Column(db.String(50), nullable=False, default='info')
    dedupe_key = db.Column(db.String(120), nullable=True)
    read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def __repr__(self):
        return f'<Notification {self.type} - {self.message[:30]}>'


# Achievement Model
class Achievement(db.Model):
    __tablename__ = 'achievements'
    # Checkpoint 1C.2: each badge can be earned at most once per user.
    __table_args__ = (
        db.UniqueConstraint('user_id', 'badge_type', name='uq_achievement_user_badge'),
    )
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


# Checkpoint 2.4: virtual savings pocket — a reservation carved out of
# one real account's balance. It never moves money: the account balance
# is unchanged, pockets only reduce *available* (unreserved) funds, and
# total reserved per account must never exceed that account's balance.
class SavingsPocket(db.Model):
    __tablename__ = 'savings_pockets'
    __table_args__ = (
        db.UniqueConstraint('user_id', 'account_id', 'name', name='uq_pocket_user_account_name'),
    )
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'), nullable=False, index=True)
    name = db.Column(db.String(80), nullable=False)
    reserved_amount = db.Column(db.Numeric(18, 2), nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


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
    # Checkpoint 3.4: recording mode per schedule.
    #   confirm  — manual record/skip only (pre-3.4 behaviour, default)
    #   reminder — due occurrences surface as reminders, never auto-record
    #   automatic — due occurrences materialize on load via the same
    #               compare-and-set + audit path (catch-up capped)
    mode = db.Column(db.String(10), nullable=False, default='confirm')
    # Basic subscription tracking (module 02): a flag on recurring
    # expenses only; no separate subscription system.
    is_subscription = db.Column(db.Boolean, nullable=False, default=False)


class ScheduleOccurrence(db.Model):
    __tablename__ = 'schedule_occurrences'
    id = db.Column(db.Integer, primary_key=True)
    schedule_id = db.Column(db.Integer, db.ForeignKey('schedules.id'), nullable=False)
    due_date = db.Column(db.Date, nullable=False)
    action = db.Column(db.String(10), nullable=False)
    # AUDIT-R2: durable linkage to the entry an occurrence materialized
    # (income or transaction). Replaces the notes==title heuristic in
    # analytics. Nullable: skipped occurrences and pre-R2 rows that
    # could not be matched by the backfill stay unlinked.
    entry_id = db.Column(db.Integer, nullable=True, index=True)
    entry_kind = db.Column(db.String(10), nullable=True)  # income | expense
    __table_args__ = (db.UniqueConstraint('schedule_id', 'due_date', name='uq_schedule_due'),)

class RevokedSession(db.Model):
    __tablename__ = 'revoked_sessions'
    jti = db.Column(db.String(36), primary_key=True)
    expires_at = db.Column(db.BigInteger, nullable=False)


# AUDIT-R3: shared auth-throttle counters (fixed 60s windows) so limits
# hold across workers/restarts, not per-process.
class AuthAttempt(db.Model):
    __tablename__ = 'auth_attempts'
    ip = db.Column(db.String(45), primary_key=True)
    endpoint = db.Column(db.String(80), primary_key=True)
    window_start = db.Column(db.Integer, primary_key=True)
    count = db.Column(db.Integer, nullable=False, default=0)


# Checkpoint 2.5: credit card liability. Charges are Transactions with
# card_id set (expenses, no account). Settlements are CreditCardPayment
# rows funded from a regular account and never counted as expenses.
# Outstanding/available are derived live from charges minus payments
# (refunds net charges). Statements/EMIs/interest are later scope.
class CreditCard(db.Model):
    __tablename__ = 'credit_cards'
    __table_args__ = (
        db.UniqueConstraint('user_id', 'name', name='uq_card_user_name'),
    )
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    name = db.Column(db.String(80), nullable=False)
    credit_limit = db.Column(db.Numeric(18, 2), nullable=False)
    statement_day = db.Column(db.Integer, nullable=False)  # 1..31
    pay_later = db.Column(db.Boolean, nullable=False, default=False, server_default='0')
    due_day = db.Column(db.Integer, nullable=False)  # 1..31
    # Phase 2.5 completion: minimum-due percentage for derived statements
    # (percent of closing outstanding, default 5).
    min_due_percent = db.Column(db.Numeric(6, 3), nullable=False, default=5)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


class CreditCardPayment(db.Model):
    __tablename__ = 'credit_card_payments'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    card_id = db.Column(db.Integer, db.ForeignKey('credit_cards.id'), nullable=False, index=True)
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'), nullable=False, index=True)
    amount = db.Column(db.Numeric(18, 2), nullable=False)
    date = db.Column(db.Date, nullable=False)
    # Phase 2.5 completion: set when this settlement pays an EMI
    # installment (NULL = ordinary card payment).
    emi_plan_id = db.Column(db.Integer, db.ForeignKey('emi_plans.id', ondelete='SET NULL'),
                            nullable=True, index=True)


# Phase 2.5 completion (user decision 2026-12-12): EMI conversion of an
# existing card charge. The charge stays ONE expense (converted once,
# never double-counted); installments are recorded as settlements
# against the plan (CreditCardPayment rows tagged with emi_plan_id,
# funded from an account like ordinary card payments — never expenses).
# Interest/fees are explicit card-linked expense entries (category
# 'Interest'/'Fee') that raise outstanding exactly once.
class EmiPlan(db.Model):
    __tablename__ = 'emi_plans'
    __table_args__ = (
        db.UniqueConstraint('transaction_id', name='uq_emi_plan_transaction'),
    )
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    card_id = db.Column(db.Integer, db.ForeignKey('credit_cards.id'), nullable=False, index=True)
    transaction_id = db.Column(db.Integer, db.ForeignKey('transactions.id'), nullable=False)
    principal_amount = db.Column(db.Numeric(18, 2), nullable=False)
    annual_rate = db.Column(db.Numeric(6, 3), nullable=False, default=0)
    tenure_months = db.Column(db.Integer, nullable=False)
    installment_amount = db.Column(db.Numeric(18, 2), nullable=False)
    start_date = db.Column(db.Date, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


# Checkpoint 2.6: loans (bank loans + personal lending/borrowing).
# Direction separates money owed by the user ('borrowed') from money
# owed to the user ('lent'). Principal and interest are always tracked
# separately: repayments carry explicit principal/interest splits (or
# auto-split by stored rate when omitted), and neither principal
# receipts nor repayments ever enter income/expense totals.
class Loan(db.Model):
    __tablename__ = 'loans'
    __table_args__ = (
        db.UniqueConstraint('user_id', 'name', name='uq_loan_user_name'),
    )
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    name = db.Column(db.String(80), nullable=False)
    direction = db.Column(db.String(10), nullable=False)  # borrowed | lent
    principal_amount = db.Column(db.Numeric(18, 2), nullable=False)
    annual_rate = db.Column(db.Numeric(6, 3), nullable=False, default=0)  # percent p.a.
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'), nullable=True, index=True)
    start_date = db.Column(db.Date, nullable=False)
    expected_emi = db.Column(db.Numeric(18, 2), nullable=True)
    next_due = db.Column(db.Date, nullable=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


class LoanRepayment(db.Model):
    __tablename__ = 'loan_repayments'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    loan_id = db.Column(db.Integer, db.ForeignKey('loans.id'), nullable=False, index=True)
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'), nullable=False, index=True)
    principal_amount = db.Column(db.Numeric(18, 2), nullable=False)
    interest_amount = db.Column(db.Numeric(18, 2), nullable=False, default=0)
    date = db.Column(db.Date, nullable=False)


# Checkpoint 3.1: income allocation templates and per-income plans.
# A template is a reusable set of rules splitting an income amount into
# destinations: savings-pocket reservations, saving-goal contributions,
# budget envelopes (planning only — budgets never move money), or an
# unallocated remainder. Applying a template (or entering manual lines)
# creates a DRAFT allocation snapshot; only approval applies effects:
# pockets' reserved amounts rise, goals' current amounts rise, budget
# amounts rise. Plans, reservations and actual transactions stay
# separate rows — allocation lines never become income/expense entries.
class AllocationTemplate(db.Model):
    __tablename__ = 'allocation_templates'
    __table_args__ = (
        db.UniqueConstraint('user_id', 'name', name='uq_allocation_template_user_name'),
    )
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    name = db.Column(db.String(80), nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    rules = db.relationship('AllocationTemplateRule', backref='template',
                            cascade='all, delete-orphan', order_by=lambda: AllocationTemplateRule.id)


class AllocationTemplateRule(db.Model):
    __tablename__ = 'allocation_template_rules'
    id = db.Column(db.Integer, primary_key=True)
    template_id = db.Column(db.Integer, db.ForeignKey('allocation_templates.id', ondelete='CASCADE'),
                            nullable=False, index=True)
    destination_kind = db.Column(db.String(10), nullable=False)  # pocket | goal | budget | spending
    pocket_id = db.Column(db.Integer, db.ForeignKey('savings_pockets.id', ondelete='SET NULL'), nullable=True)
    goal_id = db.Column(db.Integer, db.ForeignKey('saving_goals.id', ondelete='SET NULL'), nullable=True)
    budget_category = db.Column(db.String(100), nullable=True)  # '' = total budget
    mode = db.Column(db.String(10), nullable=False)  # fixed | percent
    value = db.Column(db.Numeric(18, 2), nullable=False)  # amount, or percent (<= 100, 2dp)


class IncomeAllocation(db.Model):
    __tablename__ = 'income_allocations'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    income_id = db.Column(db.Integer, db.ForeignKey('incomes.id'), nullable=False, index=True)
    template_id = db.Column(db.Integer, db.ForeignKey('allocation_templates.id', ondelete='SET NULL'),
                            nullable=True)
    template_name = db.Column(db.String(80), nullable=True)  # snapshot, survives template edits/deletes
    status = db.Column(db.String(10), nullable=False, default='draft')  # draft | approved | rejected
    total_amount = db.Column(db.Numeric(18, 2), nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    approved_at = db.Column(db.DateTime, nullable=True)
    lines = db.relationship('IncomeAllocationLine', backref='allocation',
                            cascade='all, delete-orphan', order_by=lambda: IncomeAllocationLine.id)


class IncomeAllocationLine(db.Model):
    __tablename__ = 'income_allocation_lines'
    id = db.Column(db.Integer, primary_key=True)
    allocation_id = db.Column(db.Integer, db.ForeignKey('income_allocations.id', ondelete='CASCADE'),
                              nullable=False, index=True)
    destination_kind = db.Column(db.String(10), nullable=False)  # pocket | goal | budget | spending
    pocket_id = db.Column(db.Integer, db.ForeignKey('savings_pockets.id', ondelete='SET NULL'), nullable=True)
    goal_id = db.Column(db.Integer, db.ForeignKey('saving_goals.id', ondelete='SET NULL'), nullable=True)
    budget_category = db.Column(db.String(100), nullable=True)  # '' = total budget
    destination_label = db.Column(db.String(120), nullable=True)  # snapshot for history
    mode = db.Column(db.String(10), nullable=False)  # fixed | percent
    value = db.Column(db.Numeric(18, 2), nullable=False)  # fixed amount, or percent (<= 100, 2dp)
    amount = db.Column(db.Numeric(18, 2), nullable=False)  # computed snapshot (recomputed on approve)


# Checkpoint 3.5: planned expenses (expected purchases/events/bills).
# A plan is NOT a transaction: it affects no totals until confirmed.
# Confirming creates one real audited expense (amount/category/account
# inherited) and marks the plan confirmed (one-shot); cancelling marks
# it cancelled and creates nothing. Plans never enter spending sums.
class PlannedExpense(db.Model):
    __tablename__ = 'planned_expenses'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    title = db.Column(db.String(120), nullable=False)
    category = db.Column(db.String(100), nullable=False)
    amount = db.Column(db.Numeric(18, 2), nullable=False)
    planned_date = db.Column(db.Date, nullable=False, index=True)
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id', ondelete='SET NULL'),
                           nullable=True, index=True)
    notes = db.Column(db.String(255), nullable=True)
    status = db.Column(db.String(10), nullable=False, default='planned')  # planned|confirmed|cancelled
    # A card plan settles a liability and must never create a purchase.
    card_id = db.Column(db.Integer, db.ForeignKey('credit_cards.id'), nullable=True)
    card_payment_id = db.Column(db.Integer, db.ForeignKey('credit_card_payments.id'), nullable=True)
    bill_date = db.Column(db.Date, nullable=True)
    transaction_id = db.Column(db.Integer, db.ForeignKey('transactions.id', ondelete='SET NULL'),
                               nullable=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


# Checkpoint 2.7: append-only change history for income/expense entries.
# Every create/update/delete (including undo compensations) snapshots
# before/after state as JSON text; rows are never mutated or removed by
# undo — undo appends its own compensating change. amount is stored as
# the exact two-decimal string to avoid float drift in snapshots.
class EntryChange(db.Model):
    __tablename__ = 'entry_changes'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    # Phase 2.7 completion: income|expense|adjustment|transfer|
    # card_payment|loan_repayment|emi_payment
    entry_kind = db.Column(db.String(20), nullable=False)
    entry_id = db.Column(db.Integer, nullable=False, index=True)
    action = db.Column(db.String(10), nullable=False)  # create | update | delete | undo
    before_json = db.Column(db.Text, nullable=True)
    after_json = db.Column(db.Text, nullable=True)
    undoes_change_id = db.Column(db.Integer, db.ForeignKey('entry_changes.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), index=True)


# Phase 6 (user decision 2026-12-12): bounded ecosystem controls.
# - user_preferences: one server-side row per user (theme, currency
#   label, salary anchor, optional all-amount privacy, dashboard and
#   notification choices). Currency is a display label only; amounts
#   remain INR-denominated exact decimals (no FX conversion).
# - login_sessions: one row per issued JWT jti so sessions can be
#   listed/revoked. The existing one-hour cookie remains the credential.
# - idempotency_keys: receipts for offline-queued income/expense
#   creates. A replay with the same key returns the original entry id
#   instead of duplicating the financial write.
class UserPreference(db.Model):
    __tablename__ = 'user_preferences'
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'),
                        primary_key=True)
    theme = db.Column(db.String(16), nullable=False, default='light')
    currency = db.Column(db.String(8), nullable=False, default='INR')
    salary_day = db.Column(db.Integer, nullable=True)  # 1..28, null = unset
    privacy_all_amounts = db.Column(db.Boolean, nullable=False, default=False)
    dashboard_widgets_json = db.Column(db.Text, nullable=True)
    notification_prefs_json = db.Column(db.Text, nullable=True)
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc),
                           onupdate=lambda: datetime.now(timezone.utc))


class LoginSession(db.Model):
    __tablename__ = 'login_sessions'
    __table_args__ = (
        db.UniqueConstraint('jti', name='uq_login_session_jti'),
    )
    jti = db.Column(db.String(36), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'),
                        nullable=False, index=True)
    user_agent = db.Column(db.String(300), nullable=True)
    ip_address = db.Column(db.String(45), nullable=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    expires_at = db.Column(db.BigInteger, nullable=False)
    revoked_at = db.Column(db.DateTime, nullable=True)


class IdempotencyKey(db.Model):
    __tablename__ = 'idempotency_keys'
    __table_args__ = (
        db.UniqueConstraint('user_id', 'key', name='uq_idempotency_user_key'),
    )
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'),
                        nullable=False, index=True)
    key = db.Column(db.String(80), nullable=False)
    endpoint = db.Column(db.String(80), nullable=False)
    entry_kind = db.Column(db.String(20), nullable=False)  # income | expense
    entry_id = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


class BalancePin(db.Model):
    """Separate from login credentials and intentionally excluded from backups."""
    __tablename__ = 'balance_pins'
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True)
    pin_hash = db.Column(db.String(128), nullable=False)
    minutes = db.Column(db.Integer, nullable=False)
    failures = db.Column(db.Integer, nullable=False, default=0)
    blocked_until = db.Column(db.BigInteger, nullable=False, default=0)
    grant_hash = db.Column(db.String(64))
    expires = db.Column(db.BigInteger, nullable=False, default=0)
