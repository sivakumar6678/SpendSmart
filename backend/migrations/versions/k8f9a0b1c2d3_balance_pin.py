"""Optional PIN verifier, failed attempts and short-lived unlock per owner."""
from alembic import op
import sqlalchemy as sa

revision = 'k8f9a0b1c2d3'
down_revision = 'j7e8f9a0b1c2'


def upgrade():
    op.create_table('balance_pins',
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('pin_hash', sa.String(128), nullable=False),
        sa.Column('minutes', sa.Integer(), nullable=False),
        sa.Column('failures', sa.Integer(), nullable=False),
        sa.Column('blocked_until', sa.BigInteger(), nullable=False),
        sa.Column('grant_hash', sa.String(64)),
        sa.Column('expires', sa.BigInteger(), nullable=False))


def downgrade():
    op.drop_table('balance_pins')
