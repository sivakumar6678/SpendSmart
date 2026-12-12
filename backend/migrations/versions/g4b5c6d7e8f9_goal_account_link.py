"""Add saving_goals.account_id (Phase 3 remainder).

Mutually exclusive with pocket_id at the API layer (pocket implies its
account). Allocation contributions to account-linked goals are
capacity-checked against the account. Downgrade drops the column.
"""
from alembic import op
import sqlalchemy as sa

revision = 'g4b5c6d7e8f9'
down_revision = 'f3a4b5c6d7e8'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('saving_goals') as batch:
        batch.add_column(sa.Column('account_id', sa.Integer(), nullable=True))
        batch.create_index('ix_saving_goals_account_id', ['account_id'])
        batch.create_foreign_key(
            'fk_saving_goals_account_id_accounts', 'accounts',
            ['account_id'], ['id'], ondelete='SET NULL')


def downgrade():
    with op.batch_alter_table('saving_goals') as batch:
        batch.drop_constraint('fk_saving_goals_account_id_accounts', type_='foreignkey')
        batch.drop_index('ix_saving_goals_account_id')
        batch.drop_column('account_id')
