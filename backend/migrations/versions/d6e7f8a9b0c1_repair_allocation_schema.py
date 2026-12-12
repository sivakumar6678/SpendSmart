"""Repair deployed allocation timestamp and align optional foreign-key deletion rules.

Existing deployments may have applied e9f0 before approved_at was added to
that historical file. Preserve data and repair forward. Downgrade retains
approved_at because it belongs to the preceding model/schema contract.
"""
from alembic import op
import sqlalchemy as sa

revision = 'd6e7f8a9b0c1'
down_revision = 'c3d4e5f6a7b8'
branch_labels = None
depends_on = None

TARGETS = {
    'allocation_template_rules': {'goal_id', 'pocket_id'},
    'income_allocation_lines': {'goal_id', 'pocket_id'},
    'income_allocations': {'template_id'},
    'planned_expenses': {'account_id', 'transaction_id'},
}
CONVENTION = {'fk': 'fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s'}


def change_rules(action):
    for table, columns in TARGETS.items():
        keys = sa.inspect(op.get_bind()).get_foreign_keys(table)
        with op.batch_alter_table(table, naming_convention=CONVENTION) as batch:
            for key in keys:
                if len(key['constrained_columns']) != 1 or key['constrained_columns'][0] not in columns:
                    continue
                column = key['constrained_columns'][0]
                name = key['name'] or f"fk_{table}_{column}_{key['referred_table']}"
                batch.drop_constraint(name, type_='foreignkey')
                batch.create_foreign_key(name, key['referred_table'], [column],
                                         key['referred_columns'], ondelete=action)


def upgrade():
    if 'approved_at' not in {c['name'] for c in sa.inspect(op.get_bind()).get_columns('income_allocations')}:
        op.add_column('income_allocations', sa.Column('approved_at', sa.DateTime(), nullable=True))
    change_rules('SET NULL')


def downgrade():
    change_rules(None)
