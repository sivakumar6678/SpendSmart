"""Add income allocation templates, plans and lines (Checkpoint 3.1).

Templates hold reusable rules; allocations are per-income draft plans
whose lines snapshot destination + mode/value + computed amount.
Approval applies effects (pocket reservations, goal contributions,
budget envelopes); drafts and plans never move money by themselves.
"""
from alembic import op
import sqlalchemy as sa

revision = 'e9f0a1b2c3d4'
down_revision = 'd5e6f7a8b9c0'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'allocation_templates',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=80), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'name', name='uq_allocation_template_user_name'),
    )
    op.create_index('ix_allocation_templates_user_id', 'allocation_templates', ['user_id'])
    op.create_table(
        'allocation_template_rules',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('template_id', sa.Integer(), nullable=False),
        sa.Column('destination_kind', sa.String(length=10), nullable=False),
        sa.Column('pocket_id', sa.Integer(), nullable=True),
        sa.Column('goal_id', sa.Integer(), nullable=True),
        sa.Column('budget_category', sa.String(length=100), nullable=True),
        sa.Column('mode', sa.String(length=10), nullable=False),
        sa.Column('value', sa.Numeric(18, 2), nullable=False),
        sa.ForeignKeyConstraint(['goal_id'], ['saving_goals.id']),
        sa.ForeignKeyConstraint(['pocket_id'], ['savings_pockets.id']),
        sa.ForeignKeyConstraint(['template_id'], ['allocation_templates.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_allocation_template_rules_template_id',
                    'allocation_template_rules', ['template_id'])
    op.create_table(
        'income_allocations',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('income_id', sa.Integer(), nullable=False),
        sa.Column('template_id', sa.Integer(), nullable=True),
        sa.Column('template_name', sa.String(length=80), nullable=True),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('total_amount', sa.Numeric(18, 2), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('approved_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['income_id'], ['incomes.id']),
        sa.ForeignKeyConstraint(['template_id'], ['allocation_templates.id']),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_income_allocations_user_id', 'income_allocations', ['user_id'])
    op.create_index('ix_income_allocations_income_id', 'income_allocations', ['income_id'])
    op.create_table(
        'income_allocation_lines',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('allocation_id', sa.Integer(), nullable=False),
        sa.Column('destination_kind', sa.String(length=10), nullable=False),
        sa.Column('pocket_id', sa.Integer(), nullable=True),
        sa.Column('goal_id', sa.Integer(), nullable=True),
        sa.Column('budget_category', sa.String(length=100), nullable=True),
        sa.Column('destination_label', sa.String(length=120), nullable=True),
        sa.Column('mode', sa.String(length=10), nullable=False),
        sa.Column('value', sa.Numeric(18, 2), nullable=False),
        sa.Column('amount', sa.Numeric(18, 2), nullable=False),
        sa.ForeignKeyConstraint(['allocation_id'], ['income_allocations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['goal_id'], ['saving_goals.id']),
        sa.ForeignKeyConstraint(['pocket_id'], ['savings_pockets.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_income_allocation_lines_allocation_id',
                    'income_allocation_lines', ['allocation_id'])


def downgrade():
    op.drop_index('ix_income_allocation_lines_allocation_id', table_name='income_allocation_lines')
    op.drop_table('income_allocation_lines')
    op.drop_index('ix_income_allocations_income_id', table_name='income_allocations')
    op.drop_index('ix_income_allocations_user_id', table_name='income_allocations')
    op.drop_table('income_allocations')
    op.drop_index('ix_allocation_template_rules_template_id', table_name='allocation_template_rules')
    op.drop_table('allocation_template_rules')
    op.drop_index('ix_allocation_templates_user_id', table_name='allocation_templates')
    op.drop_table('allocation_templates')
