"""Add schedules.mode + is_subscription (Checkpoint 3.4).

mode: confirm (default, manual only) | reminder | automatic.
is_subscription: basic subscription flag on recurring expenses.
Existing schedules default to confirm / not-a-subscription.
"""
from alembic import op
import sqlalchemy as sa

revision = 'b2c3d4e5f6a7'
down_revision = 'a1b2c3d4e5f6'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('schedules') as batch_op:
        batch_op.add_column(sa.Column('mode', sa.String(length=10), nullable=False,
                                      server_default='confirm'))
        batch_op.add_column(sa.Column('is_subscription', sa.Boolean(), nullable=False,
                                      server_default=sa.false()))


def downgrade():
    with op.batch_alter_table('schedules') as batch_op:
        batch_op.drop_column('is_subscription')
        batch_op.drop_column('mode')
