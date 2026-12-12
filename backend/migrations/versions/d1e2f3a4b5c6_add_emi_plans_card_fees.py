"""Add EMI plans and card minimum-due percent (Phase 2.5 completion).

emi_plans convert an existing card charge into installments (the
charge stays one expense); credit_card_payments gain emi_plan_id for
installment settlements; credit_cards gain min_due_percent for the
derived statement view. Downgrade drops all of it.
"""
from alembic import op
import sqlalchemy as sa

revision = 'd1e2f3a4b5c6'
down_revision = 'c0d1e2f3a4b5'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'emi_plans',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(),
                  sa.ForeignKey('users.id'), nullable=False, index=True),
        sa.Column('card_id', sa.Integer(),
                  sa.ForeignKey('credit_cards.id'), nullable=False, index=True),
        sa.Column('transaction_id', sa.Integer(),
                  sa.ForeignKey('transactions.id'), nullable=False),
        sa.Column('principal_amount', sa.Numeric(18, 2), nullable=False),
        sa.Column('annual_rate', sa.Numeric(6, 3), nullable=False),
        sa.Column('tenure_months', sa.Integer(), nullable=False),
        sa.Column('installment_amount', sa.Numeric(18, 2), nullable=False),
        sa.Column('start_date', sa.Date(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.UniqueConstraint('transaction_id', name='uq_emi_plan_transaction'))
    with op.batch_alter_table('credit_card_payments') as batch:
        batch.add_column(sa.Column('emi_plan_id', sa.Integer(), nullable=True))
        batch.create_index('ix_credit_card_payments_emi_plan_id', ['emi_plan_id'])
        batch.create_foreign_key(
            'fk_credit_card_payments_emi_plan_id_emi_plans', 'emi_plans',
            ['emi_plan_id'], ['id'], ondelete='SET NULL')
    with op.batch_alter_table('credit_cards') as batch:
        batch.add_column(sa.Column('min_due_percent', sa.Numeric(6, 3),
                                   nullable=False, server_default='5'))


def downgrade():
    with op.batch_alter_table('credit_cards') as batch:
        batch.drop_column('min_due_percent')
    with op.batch_alter_table('credit_card_payments') as batch:
        batch.drop_constraint('fk_credit_card_payments_emi_plan_id_emi_plans',
                              type_='foreignkey')
        batch.drop_index('ix_credit_card_payments_emi_plan_id')
        batch.drop_column('emi_plan_id')
    op.drop_table('emi_plans')
