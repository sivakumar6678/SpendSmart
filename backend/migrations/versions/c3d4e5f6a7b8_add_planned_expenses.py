"""Add planned_expenses (Checkpoint 3.5).

Forecasts kept separate from actual transactions: confirm creates one
real expense; cancel creates nothing. Confirmed plans are permanent.
"""
from alembic import op
import sqlalchemy as sa

revision = 'c3d4e5f6a7b8'
down_revision = 'b2c3d4e5f6a7'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'planned_expenses',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('title', sa.String(length=120), nullable=False),
        sa.Column('category', sa.String(length=100), nullable=False),
        sa.Column('amount', sa.Numeric(18, 2), nullable=False),
        sa.Column('planned_date', sa.Date(), nullable=False),
        sa.Column('account_id', sa.Integer(), nullable=True),
        sa.Column('notes', sa.String(length=255), nullable=True),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('transaction_id', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['account_id'], ['accounts.id']),
        sa.ForeignKeyConstraint(['transaction_id'], ['transactions.id']),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_planned_expenses_user_id', 'planned_expenses', ['user_id'])
    op.create_index('ix_planned_expenses_planned_date', 'planned_expenses', ['planned_date'])
    op.create_index('ix_planned_expenses_account_id', 'planned_expenses', ['account_id'])


def downgrade():
    op.drop_index('ix_planned_expenses_account_id', table_name='planned_expenses')
    op.drop_index('ix_planned_expenses_planned_date', table_name='planned_expenses')
    op.drop_index('ix_planned_expenses_user_id', table_name='planned_expenses')
    op.drop_table('planned_expenses')
