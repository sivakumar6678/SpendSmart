"""Add loans + repayments (Checkpoint 2.6).

Principal and interest tracked separately; repayments debit/credit the
linked account's derived balance but never enter income/expense totals.
"""
from alembic import op
import sqlalchemy as sa

revision = 'c4d5e6f7a8b9'
down_revision = 'b3c4d5e6f7a8'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'loans',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=80), nullable=False),
        sa.Column('direction', sa.String(length=10), nullable=False),
        sa.Column('principal_amount', sa.Numeric(18, 2), nullable=False),
        sa.Column('annual_rate', sa.Numeric(6, 3), nullable=False),
        sa.Column('account_id', sa.Integer(), nullable=True),
        sa.Column('start_date', sa.Date(), nullable=False),
        sa.Column('expected_emi', sa.Numeric(18, 2), nullable=True),
        sa.Column('next_due', sa.Date(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['account_id'], ['accounts.id']),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'name', name='uq_loan_user_name'),
    )
    op.create_index('ix_loans_user_id', 'loans', ['user_id'])
    op.create_index('ix_loans_account_id', 'loans', ['account_id'])
    op.create_table(
        'loan_repayments',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('loan_id', sa.Integer(), nullable=False),
        sa.Column('account_id', sa.Integer(), nullable=False),
        sa.Column('principal_amount', sa.Numeric(18, 2), nullable=False),
        sa.Column('interest_amount', sa.Numeric(18, 2), nullable=False),
        sa.Column('date', sa.Date(), nullable=False),
        sa.ForeignKeyConstraint(['account_id'], ['accounts.id']),
        sa.ForeignKeyConstraint(['loan_id'], ['loans.id']),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_loan_repayments_user_id', 'loan_repayments', ['user_id'])
    op.create_index('ix_loan_repayments_loan_id', 'loan_repayments', ['loan_id'])
    op.create_index('ix_loan_repayments_account_id', 'loan_repayments', ['account_id'])


def downgrade():
    op.drop_index('ix_loan_repayments_account_id', table_name='loan_repayments')
    op.drop_index('ix_loan_repayments_loan_id', table_name='loan_repayments')
    op.drop_index('ix_loan_repayments_user_id', table_name='loan_repayments')
    op.drop_table('loan_repayments')
    op.drop_index('ix_loans_account_id', table_name='loans')
    op.drop_index('ix_loans_user_id', table_name='loans')
    op.drop_table('loans')
