"""Add budgets.carried_from_previous for monthly rollover (Checkpoint 3.2).

Explicit carry-forward only: the source budget's amount is reduced by
the carried sum when carried, so money is never double-counted.
Effective monthly limit = amount + carried_from_previous.
"""
from alembic import op
import sqlalchemy as sa

revision = 'f0a1b2c3d4e5'
down_revision = 'e9f0a1b2c3d4'
branch_labels = None
depends_on = None


def upgrade():
    # SQLite only: ADD COLUMN cannot reference the generated
    # category_key, so it is safe there. On MySQL a plain ALTER avoids
    # Alembic batch recreation, which would try to rebuild
    # category_key from SQLAlchemy metadata as VIRTUAL — invalid on
    # MySQL (STORED there) and a syntax error on SQLite.
    if op.get_bind().dialect.name == 'sqlite':
        with op.batch_alter_table('budgets') as batch_op:
            batch_op.add_column(sa.Column(
                'carried_from_previous', sa.Numeric(18, 2), nullable=False,
                server_default='0'))
    else:
        op.add_column('budgets', sa.Column(
            'carried_from_previous', sa.Numeric(18, 2), nullable=False,
            server_default='0'))


def downgrade():
    if op.get_bind().dialect.name == 'sqlite':
        op.execute("ALTER TABLE budgets DROP COLUMN carried_from_previous")
    else:
        op.drop_column('budgets', 'carried_from_previous')
