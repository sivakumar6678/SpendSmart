"""Persist revoked session identifiers."""
from alembic import op
import sqlalchemy as sa
revision = 'd4302e19b523'
down_revision = 'c3201d98a412'
branch_labels = None
depends_on = None

def upgrade():
    op.create_table('revoked_sessions', sa.Column('jti', sa.String(36), primary_key=True),
                    sa.Column('expires_at', sa.BigInteger(), nullable=False))

def downgrade():
    op.drop_table('revoked_sessions')
