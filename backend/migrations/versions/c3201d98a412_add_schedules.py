"""Add manually approved recurring entries."""
from alembic import op
import sqlalchemy as sa

revision = 'c3201d98a412'
down_revision = 'b2108c477d12'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'schedules',
        sa.Column('id', sa.Integer, primary_key=True),
        sa.Column('user_id', sa.Integer, sa.ForeignKey('users.id'), nullable=False),
        sa.Column('title', sa.String(100), nullable=False),
        sa.Column('kind', sa.String(10), nullable=False),
        sa.Column('amount', sa.Numeric(18, 2), nullable=False),
        sa.Column('label', sa.String(100), nullable=False),
        sa.Column('payment_method', sa.String(50), nullable=False),
        sa.Column('account_id', sa.Integer, sa.ForeignKey('accounts.id')),
        sa.Column('frequency', sa.String(10), nullable=False),
        sa.Column('anchor_date', sa.Date, nullable=False),
        sa.Column('next_due', sa.Date, nullable=False),
        sa.Column('active', sa.Boolean, nullable=False),
    )
    op.create_index('ix_schedules_user_id', 'schedules', ['user_id'])
    op.create_table(
        'schedule_occurrences',
        sa.Column('id', sa.Integer, primary_key=True),
        sa.Column('schedule_id', sa.Integer, sa.ForeignKey('schedules.id'), nullable=False),
        sa.Column('due_date', sa.Date, nullable=False),
        sa.Column('action', sa.String(10), nullable=False),
        sa.UniqueConstraint('schedule_id', 'due_date', name='uq_schedule_due'),
    )


def downgrade():
    op.drop_table('schedule_occurrences')
    op.drop_table('schedules')
