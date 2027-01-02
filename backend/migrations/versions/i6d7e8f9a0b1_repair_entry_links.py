"""Restore missing subcategory constraints and MySQL audit nullability.
Abort on ambiguous data before issuing any DDL. No records are rewritten.
"""
from alembic import op
import sqlalchemy as sa

revision = 'i6d7e8f9a0b1'
down_revision = 'h5c6d7e8f9a0'
branch_labels = depends_on = None
TABLES = ('transactions', 'incomes')


def upgrade():
    conn = op.get_bind()
    if conn.scalar(sa.text('SELECT COUNT(*) FROM entry_changes WHERE entry_kind IS NULL')):
        raise RuntimeError('Reconcile missing entry kinds before upgrading')
    for table in TABLES:
        if conn.scalar(sa.text(f"""
            SELECT COUNT(*) FROM {table} e LEFT JOIN categories c
              ON e.subcategory_id = c.id AND e.user_id = c.user_id
            WHERE e.subcategory_id IS NOT NULL AND c.id IS NULL""")):
            raise RuntimeError(f'Reconcile invalid {table} subcategories before upgrading')
    if conn.dialect.name == 'mysql':
        op.alter_column('entry_changes', 'entry_kind', existing_type=sa.String(20), nullable=False)
    for table in TABLES:
        if not any(f['constrained_columns'] == ['subcategory_id']
                   for f in sa.inspect(conn).get_foreign_keys(table)):
            with op.batch_alter_table(table) as batch:
                batch.create_foreign_key(f'fk_{table}_subcategory', 'categories',
                                         ['subcategory_id'], ['id'], ondelete='SET NULL')


def downgrade():
    conn = op.get_bind()
    for table in TABLES:
        name = f'fk_{table}_subcategory'
        if any(f['name'] == name for f in sa.inspect(conn).get_foreign_keys(table)):
            with op.batch_alter_table(table) as batch:
                batch.drop_constraint(name, type_='foreignkey')
    if conn.dialect.name == 'mysql':
        op.alter_column('entry_changes', 'entry_kind', existing_type=sa.String(20), nullable=True)
