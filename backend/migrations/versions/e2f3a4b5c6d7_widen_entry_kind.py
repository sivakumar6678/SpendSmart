"""Widen entry_changes.entry_kind for movement auditing (Phase 2.7 completion).

New kinds: transfer, card_payment, loan_repayment, emi_payment.
Existing values (income/expense/adjustment) are untouched; the column
widens 10 -> 20 chars. Downgrade narrows back (fails if long kinds
exist — delete those rows first; documented, not silent).
"""
from alembic import op
import sqlalchemy as sa

revision = 'e2f3a4b5c6d7'
down_revision = 'd1e2f3a4b5c6'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('entry_changes') as batch:
        batch.alter_column('entry_kind', existing_type=sa.String(length=10),
                           type_=sa.String(length=20))


def downgrade():
    bind = op.get_bind()
    n = bind.execute(sa.text(
        "SELECT COUNT(*) FROM entry_changes WHERE LENGTH(entry_kind) > 10")).scalar()
    if n:
        raise RuntimeError(
            f'{n} entry_changes rows use widened kinds; delete them before downgrading')
    with op.batch_alter_table('entry_changes') as batch:
        batch.alter_column('entry_kind', existing_type=sa.String(length=20),
                           type_=sa.String(length=10))
