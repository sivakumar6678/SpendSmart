"""Generalize budgets to windowed scopes (Phase 3 remainder).

Adds period_kind/period_start/period_end/subcategory_id/account_id/
event_label/salary_day, backfills monthly windows from month/year, and
replaces the monthly unique key with a plain scope-identity lookup
index (widened scopes contain NULLs, which SQL uniques treat as
distinct — enforcement is the user-locked app pre-check).

Dialect notes:
- SQLite batch-mode recreation mishandles the VIRTUAL generated
  ``category_key`` column, so the SQLite path uses native ALTER/CREATE
  INDEX and adds no physical FKs (impossible without recreation).
- MySQL: the replacement index MUST be created before dropping the old
  unique — the unique's leftmost column (user_id) backs the budgets FK
  (error 1553 otherwise, observed on the live DB 2026-12-12).
- Every step is inspector-guarded so the migration is resumable after
  a partial failure (MySQL DDL is non-transactional; the live upgrade
  died midway through this revision on first attempt).
Downgrade drops the new columns and restores the monthly unique key
(fails if non-monthly rows exist — delete them first; documented).
"""
from alembic import op
import sqlalchemy as sa

revision = 'f3a4b5c6d7e8'
down_revision = 'e2f3a4b5c6d7'
branch_labels = None
depends_on = None


_BUDGET_UQ = 'uq_budget_user_category_period'
_NEW_COLUMNS = ('subcategory_id', 'account_id', 'period_kind', 'period_start',
                'period_end', 'event_label', 'salary_day')
_NEW_INDEXES = ('ix_budgets_subcategory_id', 'ix_budgets_account_id',
                'ix_budgets_period_start')


def _columns(bind):
    insp = sa.inspect(bind)
    return {c['name'] for c in insp.get_columns('budgets')}


def _index_names(bind):
    insp = sa.inspect(bind)
    names = {i['name'] for i in insp.get_indexes('budgets')}
    names |= {c['name'] for c in insp.get_unique_constraints('budgets')}
    return names


def _fk_names(bind):
    insp = sa.inspect(bind)
    return {fk['name'] for fk in insp.get_foreign_keys('budgets')}


def _col(name, type_, **kw):
    return sa.Column(name, type_, **kw)


def upgrade():
    bind = op.get_bind()
    dialect = bind.dialect.name
    existing_cols = _columns(bind)
    existing_idx = _index_names(bind)
    existing_fks = _fk_names(bind)

    defs = {
        'subcategory_id': _col('subcategory_id', sa.Integer()),
        'account_id': _col('account_id', sa.Integer()),
        'period_kind': _col('period_kind', sa.String(length=12),
                            nullable=False, server_default='monthly'),
        'period_start': _col('period_start', sa.Date()),
        'period_end': _col('period_end', sa.Date()),
        'event_label': _col('event_label', sa.String(length=120)),
        'salary_day': _col('salary_day', sa.Integer()),
    }

    if dialect == 'sqlite':
        # Legacy unique invariant is a unique index on SQLite.
        op.execute(f'DROP INDEX IF EXISTS {_BUDGET_UQ}')
        sqlite_defs = {
            'subcategory_id': 'ALTER TABLE budgets ADD COLUMN subcategory_id INTEGER',
            'account_id': 'ALTER TABLE budgets ADD COLUMN account_id INTEGER',
            'period_kind': "ALTER TABLE budgets ADD COLUMN period_kind VARCHAR(12) "
                           "NOT NULL DEFAULT 'monthly'",
            'period_start': 'ALTER TABLE budgets ADD COLUMN period_start DATE',
            'period_end': 'ALTER TABLE budgets ADD COLUMN period_end DATE',
            'event_label': 'ALTER TABLE budgets ADD COLUMN event_label VARCHAR(120)',
            'salary_day': 'ALTER TABLE budgets ADD COLUMN salary_day INTEGER',
        }
        for name in _NEW_COLUMNS:
            if name not in existing_cols:
                op.execute(sqlite_defs[name])
        for idx, col in (('ix_budgets_subcategory_id', 'subcategory_id'),
                         ('ix_budgets_account_id', 'account_id'),
                         ('ix_budgets_period_start', 'period_start')):
            if idx not in existing_idx:
                op.execute(f'CREATE INDEX {idx} ON budgets ({col})')
    else:
        # MySQL (and others): batch alter for columns/FKs/indexes, but
        # create the replacement scope index BEFORE dropping the old
        # unique (its user_id leftmost column backs the budgets FK).
        with op.batch_alter_table('budgets') as batch:
            for name in _NEW_COLUMNS:
                if name not in existing_cols:
                    batch.add_column(defs[name])
            for idx, col in (('ix_budgets_subcategory_id', 'subcategory_id'),
                             ('ix_budgets_account_id', 'account_id'),
                             ('ix_budgets_period_start', 'period_start')):
                if idx not in existing_idx:
                    batch.create_index(idx, [col])
            if 'fk_budgets_subcategory_id_categories' not in existing_fks:
                batch.create_foreign_key(
                    'fk_budgets_subcategory_id_categories', 'categories',
                    ['subcategory_id'], ['id'], ondelete='SET NULL')
            if 'fk_budgets_account_id_accounts' not in existing_fks:
                batch.create_foreign_key(
                    'fk_budgets_account_id_accounts', 'accounts',
                    ['account_id'], ['id'], ondelete='SET NULL')
            if 'ix_budget_scope_identity' not in existing_idx:
                batch.create_index(
                    'ix_budget_scope_identity',
                    ['user_id', 'category_key', 'subcategory_id', 'account_id',
                     'period_kind', 'period_start'])
            if _BUDGET_UQ in existing_idx:
                batch.drop_constraint(_BUDGET_UQ, type_='unique')

    # Backfill monthly windows (idempotent: recomputing the same values).
    if dialect == 'mysql':
        op.execute(
            "UPDATE budgets SET "
            "period_start = STR_TO_DATE(CONCAT(year, '-', LPAD(month, 2, '0'), '-01'), '%Y-%m-%d'), "
            "period_end = DATE_ADD(STR_TO_DATE(CONCAT(year, '-', LPAD(month, 2, '0'), '-01'), '%Y-%m-%d'), "
            "INTERVAL 1 MONTH) WHERE period_kind = 'monthly'")
    elif dialect == 'sqlite':
        op.execute(
            "UPDATE budgets SET period_start = date(year || '-' || "
            "printf('%02d', month) || '-01'), period_end = date(year || '-' || "
            "printf('%02d', month) || '-01', '+1 month') "
            "WHERE period_kind = 'monthly'")
        if 'ix_budget_scope_identity' not in existing_idx:
            op.execute(
                'CREATE INDEX ix_budget_scope_identity ON budgets '
                '(user_id, category_key, subcategory_id, account_id, '
                'period_kind, period_start)')


def downgrade():
    bind = op.get_bind()
    dialect = bind.dialect.name
    n = bind.execute(sa.text(
        "SELECT COUNT(*) FROM budgets WHERE period_kind <> 'monthly'")).scalar()
    if n:
        raise RuntimeError(
            f'{n} non-monthly budgets exist; delete them before downgrading')

    existing_cols = _columns(bind)
    existing_idx = _index_names(bind)
    existing_fks = _fk_names(bind)

    if dialect == 'sqlite':
        op.execute(f'DROP INDEX IF EXISTS {_BUDGET_UQ}')
        op.execute('DROP INDEX IF EXISTS ix_budget_scope_identity')
        for idx in _NEW_INDEXES:
            op.execute(f'DROP INDEX IF EXISTS {idx}')
        for name in ('salary_day', 'event_label', 'period_end', 'period_start',
                     'period_kind', 'account_id', 'subcategory_id'):
            if name in existing_cols:
                op.execute(f'ALTER TABLE budgets DROP COLUMN {name}')
        op.execute(
            f'CREATE UNIQUE INDEX {_BUDGET_UQ} ON budgets '
            '(user_id, category_key, month, year)')
        return

    with op.batch_alter_table('budgets') as batch:
        for fk in ('fk_budgets_subcategory_id_categories',
                   'fk_budgets_account_id_accounts'):
            if fk in existing_fks:
                batch.drop_constraint(fk, type_='foreignkey')
        if 'ix_budget_scope_identity' in existing_idx:
            batch.drop_index('ix_budget_scope_identity')
        if _BUDGET_UQ not in existing_idx:
            batch.create_unique_constraint(
                _BUDGET_UQ,
                ['user_id', 'category_key', 'month', 'year'])
        for idx in _NEW_INDEXES:
            if idx in existing_idx:
                batch.drop_index(idx)
        for name in ('salary_day', 'event_label', 'period_end', 'period_start',
                     'period_kind', 'account_id', 'subcategory_id'):
            if name in existing_cols:
                batch.drop_column(name)
