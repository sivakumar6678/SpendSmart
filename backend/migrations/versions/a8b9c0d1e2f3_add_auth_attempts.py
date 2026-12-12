"""Add auth_attempts for shared auth throttling (AUDIT-R3).

Fixed-window counters keyed by (ip, endpoint, window_start) so the
login/signup/recovery limits hold across workers and restarts.
Downgrade drops the table (counters are ephemeral by design).
"""
from alembic import op
import sqlalchemy as sa

revision = 'a8b9c0d1e2f3'
down_revision = 'f7a8b9c0d1e2'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'auth_attempts',
        sa.Column('ip', sa.String(length=45), nullable=False),
        sa.Column('endpoint', sa.String(length=80), nullable=False),
        sa.Column('window_start', sa.Integer(), nullable=False),
        sa.Column('count', sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint('ip', 'endpoint', 'window_start'))


def downgrade():
    op.drop_table('auth_attempts')
