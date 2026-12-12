"""Add durable occurrence-to-entry linkage (AUDIT-R2).

schedule_occurrences gain entry_id/entry_kind so analytics can sum
schedule-created entries through the occurrence row instead of the
notes==title heuristic. Backfill links only unambiguous historical
matches (same user/kind/amount/date/notes=title, exactly one
candidate not already linked); anything else stays NULL — no rows
are invented or deleted. Downgrade drops the columns.
"""
from alembic import op
import sqlalchemy as sa

revision = 'f7a8b9c0d1e2'
down_revision = 'd6e7f8a9b0c1'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('schedule_occurrences') as batch:
        batch.add_column(sa.Column('entry_id', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('entry_kind', sa.String(length=10), nullable=True))
        batch.create_index('ix_schedule_occurrences_entry_id', ['entry_id'])

    bind = op.get_bind()
    already_linked = {
        (kind, entry_id) for entry_id, kind in bind.execute(sa.text(
            "SELECT entry_id, entry_kind FROM schedule_occurrences "
            "WHERE entry_id IS NOT NULL")).fetchall()}
    rows = bind.execute(sa.text(
        "SELECT o.id AS occ_id, s.user_id, s.kind, s.amount, s.title, o.due_date "
        "FROM schedule_occurrences o JOIN schedules s ON s.id = o.schedule_id "
        "WHERE o.action = 'record' AND o.entry_id IS NULL")).fetchall()
    for occ_id, user_id, kind, amount, title, due in rows:
        table = 'incomes' if kind == 'income' else 'transactions'
        candidates = [r[0] for r in bind.execute(sa.text(
            f"SELECT id FROM {table} WHERE user_id = :u AND amount = :a "
            "AND date = :d AND notes = :t ORDER BY id"),
            {'u': user_id, 'a': amount, 'd': due, 't': title}).fetchall()
            if (kind, r[0]) not in already_linked]
        if len(candidates) == 1:
            bind.execute(sa.text(
                "UPDATE schedule_occurrences SET entry_id = :e, entry_kind = :k "
                "WHERE id = :o"), {'e': candidates[0], 'k': kind, 'o': occ_id})
            already_linked.add((kind, candidates[0]))


def downgrade():
    with op.batch_alter_table('schedule_occurrences') as batch:
        batch.drop_index('ix_schedule_occurrences_entry_id')
        batch.drop_column('entry_kind')
        batch.drop_column('entry_id')
