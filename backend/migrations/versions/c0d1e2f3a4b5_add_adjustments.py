"""Add adjustments: signed balance-only corrections (Phase 2.3 remainder).

Adjustments move derived account balances but never enter
income/expense totals (user decision 2026-12-12). Downgrade drops all.
"""
from alembic import op
import sqlalchemy as sa

revision = 'c0d1e2f3a4b5'
down_revision = 'b9c0d1e2f3a4'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'adjustments',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(),
                  sa.ForeignKey('users.id'), nullable=False, index=True),
        sa.Column('account_id', sa.Integer(),
                  sa.ForeignKey('accounts.id'), nullable=True, index=True),
        sa.Column('amount', sa.Numeric(18, 2), nullable=False),
        sa.Column('date', sa.Date(), nullable=False, index=True),
        sa.Column('notes', sa.String(length=255), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True))


def downgrade():
    op.drop_table('adjustments')
