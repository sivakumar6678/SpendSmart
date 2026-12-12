"""Add credit cards + payments and transactions.card_id (Checkpoint 2.5).

Charges: transactions.card_id set (expense + liability, no account).
Settlements: credit_card_payments funded from an account (never an
expense). Outstanding is derived live; no stored balance to drift.
"""
from alembic import op
import sqlalchemy as sa

revision = 'b3c4d5e6f7a8'
down_revision = 'a7b8c9d0e1f2'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'credit_cards',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=80), nullable=False),
        sa.Column('credit_limit', sa.Numeric(18, 2), nullable=False),
        sa.Column('statement_day', sa.Integer(), nullable=False),
        sa.Column('due_day', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'name', name='uq_card_user_name'),
    )
    op.create_index('ix_credit_cards_user_id', 'credit_cards', ['user_id'])
    op.create_table(
        'credit_card_payments',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('card_id', sa.Integer(), nullable=False),
        sa.Column('account_id', sa.Integer(), nullable=False),
        sa.Column('amount', sa.Numeric(18, 2), nullable=False),
        sa.Column('date', sa.Date(), nullable=False),
        sa.ForeignKeyConstraint(['account_id'], ['accounts.id']),
        sa.ForeignKeyConstraint(['card_id'], ['credit_cards.id']),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_credit_card_payments_user_id', 'credit_card_payments', ['user_id'])
    op.create_index('ix_credit_card_payments_card_id', 'credit_card_payments', ['card_id'])
    op.create_index('ix_credit_card_payments_account_id', 'credit_card_payments', ['account_id'])
    with op.batch_alter_table('transactions') as batch_op:
        batch_op.add_column(sa.Column('card_id', sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            'fk_transaction_card', 'credit_cards', ['card_id'], ['id'])
        batch_op.create_index('ix_transactions_card_id', ['card_id'])


def downgrade():
    with op.batch_alter_table('transactions') as batch_op:
        batch_op.drop_index('ix_transactions_card_id')
        batch_op.drop_constraint('fk_transaction_card', type_='foreignkey')
        batch_op.drop_column('card_id')
    op.drop_index('ix_credit_card_payments_account_id', table_name='credit_card_payments')
    op.drop_index('ix_credit_card_payments_card_id', table_name='credit_card_payments')
    op.drop_index('ix_credit_card_payments_user_id', table_name='credit_card_payments')
    op.drop_table('credit_card_payments')
    op.drop_index('ix_credit_cards_user_id', table_name='credit_cards')
    op.drop_table('credit_cards')
