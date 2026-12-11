"""Use fixed-scale decimal columns for money."""

from alembic import op
import sqlalchemy as sa

revision = 'a81d4976b312'
down_revision = '6b1790d22f0b'
branch_labels = None
depends_on = None

COLUMNS = {
    'users': [('account_balance', True)],
    'incomes': [('amount', False)],
    'transactions': [('amount', False)],
    'budgets': [('amount', False)],
    'saving_goals': [('target_amount', False), ('current_amount', True)],
}


def change_money_type(previous_type, new_type):
    for table, columns in COLUMNS.items():
        with op.batch_alter_table(table) as batch:
            for column, nullable in columns:
                batch.alter_column(column, existing_type=previous_type,
                                   type_=new_type, existing_nullable=nullable)


def upgrade():
    change_money_type(sa.Float(), sa.Numeric(18, 2))


def downgrade():
    change_money_type(sa.Numeric(18, 2), sa.Float())
