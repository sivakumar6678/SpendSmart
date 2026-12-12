"""Extend saving_goals for Checkpoint 3.3: priority, linked pocket, kind.

priority 1..5 (default 3), pocket_id nullable FK (SET NULL on delete),
kind 'goal' | 'emergency_fund'. Existing goals default to priority 3,
no pocket, kind 'goal' — no data changes.
"""
from alembic import op
import sqlalchemy as sa

revision = 'a1b2c3d4e5f6'
down_revision = 'f0a1b2c3d4e5'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('saving_goals') as batch_op:
        batch_op.add_column(sa.Column('priority', sa.Integer(), nullable=False, server_default='3'))
        batch_op.add_column(sa.Column('pocket_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('kind', sa.String(length=20), nullable=False, server_default='goal'))
        batch_op.create_foreign_key(
            'fk_saving_goal_pocket', 'savings_pockets', ['pocket_id'], ['id'],
            ondelete='SET NULL')
        batch_op.create_index('ix_saving_goals_pocket_id', ['pocket_id'])


def downgrade():
    with op.batch_alter_table('saving_goals') as batch_op:
        batch_op.drop_index('ix_saving_goals_pocket_id')
        batch_op.drop_constraint('fk_saving_goal_pocket', type_='foreignkey')
        batch_op.drop_column('kind')
        batch_op.drop_column('pocket_id')
        batch_op.drop_column('priority')
