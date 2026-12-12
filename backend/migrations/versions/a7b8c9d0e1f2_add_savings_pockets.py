"""Add savings_pockets (Checkpoint 2.4).

Virtual reservations inside real accounts: no money movement, pockets
reduce available balance only. UNIQUE(user_id, account_id, name).
"""
from alembic import op
import sqlalchemy as sa

revision = 'a7b8c9d0e1f2'
down_revision = 'f2a3b4c5d6e7'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'savings_pockets',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('account_id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=80), nullable=False),
        sa.Column('reserved_amount', sa.Numeric(18, 2), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['account_id'], ['accounts.id']),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'account_id', 'name',
                            name='uq_pocket_user_account_name'),
    )
    op.create_index('ix_savings_pockets_user_id', 'savings_pockets', ['user_id'])
    op.create_index('ix_savings_pockets_account_id', 'savings_pockets', ['account_id'])


def downgrade():
    op.drop_index('ix_savings_pockets_account_id', table_name='savings_pockets')
    op.drop_index('ix_savings_pockets_user_id', table_name='savings_pockets')
    op.drop_table('savings_pockets')
