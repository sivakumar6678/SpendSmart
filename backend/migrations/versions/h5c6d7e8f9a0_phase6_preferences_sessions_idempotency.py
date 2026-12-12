"""Phase 6 foundations: preferences, login sessions, idempotency receipts.

- user_preferences: server-side per-user theme/currency/salary/privacy/
  dashboard/notification choices (currency is a label only; no FX).
- login_sessions: one row per issued JWT jti for list/revoke support.
- idempotency_keys: receipts for offline-queued income/expense creates;
  UNIQUE(user_id, key) makes replay return the original entry.
Downgrade drops all three tables.
"""
from alembic import op
import sqlalchemy as sa

revision = 'h5c6d7e8f9a0'
down_revision = 'g4b5c6d7e8f9'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'user_preferences',
        sa.Column('user_id', sa.Integer(),
                  sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('theme', sa.String(length=16), nullable=False, server_default='light'),
        sa.Column('currency', sa.String(length=8), nullable=False, server_default='INR'),
        sa.Column('salary_day', sa.Integer(), nullable=True),
        sa.Column('privacy_all_amounts', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('dashboard_widgets_json', sa.Text(), nullable=True),
        sa.Column('notification_prefs_json', sa.Text(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True))
    op.create_table(
        'login_sessions',
        sa.Column('jti', sa.String(length=36), primary_key=True),
        sa.Column('user_id', sa.Integer(),
                  sa.ForeignKey('users.id', ondelete='CASCADE'),
                  nullable=False, index=True),
        sa.Column('user_agent', sa.String(length=300), nullable=True),
        sa.Column('ip_address', sa.String(length=45), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('expires_at', sa.BigInteger(), nullable=False),
        sa.Column('revoked_at', sa.DateTime(), nullable=True),
        sa.UniqueConstraint('jti', name='uq_login_session_jti'))
    op.create_table(
        'idempotency_keys',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(),
                  sa.ForeignKey('users.id', ondelete='CASCADE'),
                  nullable=False, index=True),
        sa.Column('key', sa.String(length=80), nullable=False),
        sa.Column('endpoint', sa.String(length=80), nullable=False),
        sa.Column('entry_kind', sa.String(length=20), nullable=False),
        sa.Column('entry_id', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.UniqueConstraint('user_id', 'key', name='uq_idempotency_user_key'))


def downgrade():
    op.drop_table('idempotency_keys')
    op.drop_table('login_sessions')
    op.drop_table('user_preferences')
