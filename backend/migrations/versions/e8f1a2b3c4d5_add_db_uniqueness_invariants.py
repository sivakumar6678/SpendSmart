"""Add DB uniqueness invariants for budgets, achievements, notifications.

Checkpoint 1C.2. Revises d4302e19b523 (head).
- budgets: stored generated category_key + UNIQUE(user_id, category_key, month, year)
- achievements: UNIQUE(user_id, badge_type)
- notifications: nullable dedupe_key + UNIQUE(user_id, dedupe_key) (NULLs never conflict)

Duplicate rows abort the migration before DDL; reconciliation requires explicit review.
"""
from alembic import op
import sqlalchemy as sa

revision = 'e8f1a2b3c4d5'
down_revision = 'd4302e19b523'
branch_labels = None
depends_on = None

_BUDGET_UQ = 'uq_budget_user_category_period'
_ACHIEVEMENT_UQ = 'uq_achievement_user_badge'
_NOTIFICATION_UQ = 'uq_notification_user_dedupe'
_CATEGORY_KEY_EXPR = "lower(trim(coalesce(category, '')))"


def upgrade():
    bind = op.get_bind()
    dialect = bind.dialect.name

    # Never discard financial records to make a constraint fit. Stop before
    # DDL so an operator can review duplicates on a backed-up copy.
    for table, keys in (
        ('budgets', f'user_id, {_CATEGORY_KEY_EXPR}, month, year'),
        ('achievements', 'user_id, badge_type'),
    ):
        duplicates = bind.execute(sa.text(
            f'SELECT COUNT(*) FROM (SELECT 1 FROM {table} '
            f'GROUP BY {keys} HAVING COUNT(*) > 1) AS duplicates'
        )).scalar()
        if duplicates:
            raise RuntimeError(f'Duplicate {table} require explicit reconciliation before migration; no rows deleted')

    # 2. budgets.category_key as a stored generated column, then unique key.
    if dialect == 'mysql':
        op.execute(
            "ALTER TABLE budgets ADD COLUMN category_key VARCHAR(100) "
            f"GENERATED ALWAYS AS ({_CATEGORY_KEY_EXPR}) STORED NOT NULL"
        )
        op.create_unique_constraint(
            _BUDGET_UQ, 'budgets',
            ['user_id', 'category_key', 'month', 'year'])
    elif dialect == 'sqlite':
        # SQLite forbids ADD COLUMN ... STORED (existing rows cannot be
        # computed); VIRTUAL computes on read and enforces identically
        # under the unique index below.
        op.execute(
            "ALTER TABLE budgets ADD COLUMN category_key VARCHAR(100) "
            f"GENERATED ALWAYS AS ({_CATEGORY_KEY_EXPR}) VIRTUAL NOT NULL"
        )
        # A unique index enforces the same invariant without a table
        # recreation (which could lose the generated-column expression).
        # SQLAlchemy metadata declares it as a UniqueConstraint; on SQLite
        # both compile to a unique index over the same columns.
        op.execute(
            f"CREATE UNIQUE INDEX {_BUDGET_UQ} "
            "ON budgets (user_id, category_key, month, year)"
        )
    else:  # pragma: no cover - fallback for other dialects
        with op.batch_alter_table('budgets') as batch_op:
            batch_op.add_column(sa.Column(
                'category_key', sa.String(length=100), nullable=False,
                server_default=''))
            batch_op.create_unique_constraint(
                _BUDGET_UQ, ['user_id', 'category_key', 'month', 'year'])

    # 3. achievements: one row per (user, badge).
    with op.batch_alter_table('achievements') as batch_op:
        batch_op.create_unique_constraint(
            _ACHIEVEMENT_UQ, ['user_id', 'badge_type'])

    # 4. notifications: optional singleton key (NULL = repeatable event).
    with op.batch_alter_table('notifications') as batch_op:
        batch_op.add_column(sa.Column(
            'dedupe_key', sa.String(length=120), nullable=True))
        batch_op.create_unique_constraint(
            _NOTIFICATION_UQ, ['user_id', 'dedupe_key'])


def downgrade():
    bind = op.get_bind()
    dialect = bind.dialect.name

    with op.batch_alter_table('notifications') as batch_op:
        batch_op.drop_constraint(_NOTIFICATION_UQ, type_='unique')
        batch_op.drop_column('dedupe_key')

    with op.batch_alter_table('achievements') as batch_op:
        batch_op.drop_constraint(_ACHIEVEMENT_UQ, type_='unique')

    if dialect == 'mysql':
        op.drop_constraint(_BUDGET_UQ, 'budgets', type_='unique')
        op.execute("ALTER TABLE budgets DROP COLUMN category_key")
    elif dialect == 'sqlite':
        op.execute(f"DROP INDEX {_BUDGET_UQ}")
        op.execute("ALTER TABLE budgets DROP COLUMN category_key")
    else:  # pragma: no cover
        with op.batch_alter_table('budgets') as batch_op:
            batch_op.drop_constraint(_BUDGET_UQ, type_='unique')
            batch_op.drop_column('category_key')
