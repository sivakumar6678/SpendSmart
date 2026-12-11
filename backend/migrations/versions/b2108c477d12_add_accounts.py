"""Add account tracking while preserving unassigned history."""

from alembic import op
import sqlalchemy as sa

revision = 'b2108c477d12'
down_revision = 'a81d4976b312'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'accounts',
        sa.Column('id', sa.Integer, primary_key=True),
        sa.Column('user_id', sa.Integer, sa.ForeignKey('users.id'), nullable=False),
        sa.Column('name', sa.String(80), nullable=False),
        sa.Column('kind', sa.String(16), nullable=False),
        sa.Column('opening_balance', sa.Numeric(18, 2), nullable=False),
    )
    op.create_index('ix_accounts_user_id', 'accounts', ['user_id'])
    op.create_table(
        'account_transfers',
        sa.Column('id', sa.Integer, primary_key=True),
        sa.Column('user_id', sa.Integer, sa.ForeignKey('users.id'), nullable=False),
        sa.Column('from_account_id', sa.Integer, sa.ForeignKey('accounts.id'), nullable=False),
        sa.Column('to_account_id', sa.Integer, sa.ForeignKey('accounts.id'), nullable=False),
        sa.Column('amount', sa.Numeric(18, 2), nullable=False),
        sa.Column('date', sa.Date, nullable=False),
    )
    op.create_index('ix_account_transfers_user_id', 'account_transfers', ['user_id'])
    for table in ('incomes', 'transactions'):
        if op.get_context().dialect.name == 'sqlite':
            op.execute(f'ALTER TABLE {table} ADD COLUMN account_id INTEGER REFERENCES accounts(id)')
            op.create_index(f'ix_{table}_account_id', table, ['account_id'])
        else:
            with op.batch_alter_table(table) as batch:
                batch.add_column(sa.Column('account_id', sa.Integer, nullable=True))
                batch.create_foreign_key(f'fk_{table}_account_id', 'accounts', ['account_id'], ['id'])
                batch.create_index(f'ix_{table}_account_id', ['account_id'])


def downgrade():
    for table in ('incomes', 'transactions'):
        with op.batch_alter_table(table, naming_convention={'fk': 'fk_%(table_name)s_%(column_0_name)s'}) as batch:
            batch.drop_index(f'ix_{table}_account_id')
            batch.drop_constraint(f'fk_{table}_account_id', type_='foreignkey')
            batch.drop_column('account_id')
    op.drop_table('account_transfers')
    op.drop_table('accounts')
