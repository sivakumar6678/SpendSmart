"""Add owned categories/subcategories and tags (Phase 2.2).

Creates categories, tags, transaction_tags, income_tags and adds
subcategory_id to transactions/incomes. Existing category/source
strings are untouched (denormalized); predefined entities are seeded
lazily by the API on first taxonomy read. Downgrade drops all of it.
"""
from alembic import op
import sqlalchemy as sa

revision = 'b9c0d1e2f3a4'
down_revision = 'a8b9c0d1e2f3'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'categories',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(),
                  sa.ForeignKey('users.id'), nullable=False, index=True),
        sa.Column('kind', sa.String(length=10), nullable=False),
        sa.Column('parent_id', sa.Integer(),
                  sa.ForeignKey('categories.id', ondelete='CASCADE'),
                  nullable=True, index=True),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.UniqueConstraint('user_id', 'kind', 'parent_id', 'name',
                            name='uq_category_user_kind_parent_name'))
    op.create_table(
        'tags',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(),
                  sa.ForeignKey('users.id'), nullable=False, index=True),
        sa.Column('name', sa.String(length=50), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.UniqueConstraint('user_id', 'name', name='uq_tag_user_name'))
    op.create_table(
        'transaction_tags',
        sa.Column('transaction_id', sa.Integer(),
                  sa.ForeignKey('transactions.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('tag_id', sa.Integer(),
                  sa.ForeignKey('tags.id', ondelete='CASCADE'), primary_key=True),
        sa.UniqueConstraint('transaction_id', 'tag_id', name='uq_transaction_tag'))
    op.create_table(
        'income_tags',
        sa.Column('income_id', sa.Integer(),
                  sa.ForeignKey('incomes.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('tag_id', sa.Integer(),
                  sa.ForeignKey('tags.id', ondelete='CASCADE'), primary_key=True),
        sa.UniqueConstraint('income_id', 'tag_id', name='uq_income_tag'))
    with op.batch_alter_table('transactions') as batch:
        batch.add_column(sa.Column('subcategory_id', sa.Integer(), nullable=True))
        batch.create_index('ix_transactions_subcategory_id', ['subcategory_id'])
    with op.batch_alter_table('incomes') as batch:
        batch.add_column(sa.Column('subcategory_id', sa.Integer(), nullable=True))
        batch.create_index('ix_incomes_subcategory_id', ['subcategory_id'])


def downgrade():
    with op.batch_alter_table('incomes') as batch:
        batch.drop_index('ix_incomes_subcategory_id')
        batch.drop_column('subcategory_id')
    with op.batch_alter_table('transactions') as batch:
        batch.drop_index('ix_transactions_subcategory_id')
        batch.drop_column('subcategory_id')
    op.drop_table('income_tags')
    op.drop_table('transaction_tags')
    op.drop_table('tags')
    op.drop_table('categories')
