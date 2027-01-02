"""Optional card and settlement links. Preserve existing plans without guessing links."""
from alembic import op
import sqlalchemy as sa

revision = 'l9a0b1c2d3e4'
down_revision = 'k8f9a0b1c2d3'
links = {'card_id': 'credit_cards', 'card_payment_id': 'credit_card_payments'}


def upgrade():
    op.add_column('planned_expenses', sa.Column('bill_date', sa.Date(), nullable=True))
    for column, table in links.items():
        if op.get_bind().dialect.name == 'sqlite':
            op.execute(f'ALTER TABLE planned_expenses ADD COLUMN {column} INTEGER REFERENCES {table}(id)')
        else:
            op.add_column('planned_expenses', sa.Column(column, sa.Integer(), nullable=True))
            op.create_foreign_key('fk_plan_' + column, 'planned_expenses', table, [column], ['id'])


def downgrade():
    if op.get_bind().scalar(sa.text(
            'SELECT COUNT(*) FROM planned_expenses WHERE card_id IS NOT NULL OR card_payment_id IS NOT NULL')):
        raise RuntimeError('Cannot discard card settlement links. Reconcile linked plans before downgrading.')
    for column in links:
        if op.get_bind().dialect.name != 'sqlite':
            op.drop_constraint('fk_plan_' + column, 'planned_expenses', type_='foreignkey')
        op.drop_column('planned_expenses', column)
    op.drop_column('planned_expenses', 'bill_date')
