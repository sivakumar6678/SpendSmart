"""Add transactions.refund_of for expense refunds (Checkpoint 2.3).

Nullable self-FK: NULL = ordinary expense, non-NULL = refund linked to
the original expense owned by the same user. Existing rows unaffected.
"""
from alembic import op
import sqlalchemy as sa

revision = 'f2a3b4c5d6e7'
down_revision = 'e8f1a2b3c4d5'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('transactions') as batch_op:
        batch_op.add_column(sa.Column('refund_of', sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            'fk_transaction_refund_of', 'transactions', ['refund_of'], ['id'])
        batch_op.create_index('ix_transactions_refund_of', ['refund_of'])


def downgrade():
    with op.batch_alter_table('transactions') as batch_op:
        batch_op.drop_index('ix_transactions_refund_of')
        batch_op.drop_constraint('fk_transaction_refund_of', type_='foreignkey')
        batch_op.drop_column('refund_of')
