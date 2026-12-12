"""Add entry_changes audit log (Checkpoint 2.7).

Append-only snapshots enabling change history and undo via compensating
entries; history itself is never rewritten.
"""
from alembic import op
import sqlalchemy as sa

revision = 'd5e6f7a8b9c0'
down_revision = 'c4d5e6f7a8b9'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'entry_changes',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('entry_kind', sa.String(length=10), nullable=False),
        sa.Column('entry_id', sa.Integer(), nullable=False),
        sa.Column('action', sa.String(length=10), nullable=False),
        sa.Column('before_json', sa.Text(), nullable=True),
        sa.Column('after_json', sa.Text(), nullable=True),
        sa.Column('undoes_change_id', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['undoes_change_id'], ['entry_changes.id']),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_entry_changes_user_id', 'entry_changes', ['user_id'])
    op.create_index('ix_entry_changes_entry_id', 'entry_changes', ['entry_id'])
    op.create_index('ix_entry_changes_created_at', 'entry_changes', ['created_at'])


def downgrade():
    op.drop_index('ix_entry_changes_created_at', table_name='entry_changes')
    op.drop_index('ix_entry_changes_entry_id', table_name='entry_changes')
    op.drop_index('ix_entry_changes_user_id', table_name='entry_changes')
    op.drop_table('entry_changes')
