"""Persist Pay Later and associate separately paid fees with loans."""
from alembic import op
import sqlalchemy as sa

revision = 'j7e8f9a0b1c2'
down_revision = 'i6d7e8f9a0b1'


def upgrade():
    op.add_column('credit_cards', sa.Column('pay_later', sa.Boolean(), nullable=False, server_default='0'))
    if op.get_bind().dialect.name == 'sqlite':
        op.execute('ALTER TABLE transactions ADD COLUMN loan_fee_id INTEGER REFERENCES loans(id)')
    else:
        op.add_column('transactions', sa.Column('loan_fee_id', sa.Integer(), nullable=True))
        op.create_foreign_key('fk_transaction_loan_fee', 'transactions', 'loans', ['loan_fee_id'], ['id'])


def downgrade():
    if op.get_bind().dialect.name != 'sqlite':
        op.drop_constraint('fk_transaction_loan_fee', 'transactions', type_='foreignkey')
    op.drop_column('transactions', 'loan_fee_id')
    op.drop_column('credit_cards', 'pay_later')
