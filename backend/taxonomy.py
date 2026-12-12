"""Phase 2.2: owned category/subcategory taxonomy + tags.

Categories are per-user entities (kind expense|income); subcategories
are child categories. Transactions/incomes keep denormalized
category/source strings — renaming an entity rewrites those strings
for the owner's rows so aggregates (budgets, analytics, overview)
stay consistent without touching their code.

Predefined names mirror frontend categoryOptions.js exactly; they are
seeded lazily per user on first taxonomy read (values unchanged from
the old free-text lists).
"""
from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy.exc import IntegrityError

from extensions import db
from models import Category, Income, Tag, Transaction, User

taxonomy_bp = Blueprint('taxonomy', __name__)

PREDEFINED_EXPENSE = ['Food', 'Transport', 'Entertainment', 'Shopping',
                      'Bills', 'Health', 'Education', 'Others']
PREDEFINED_INCOME = ['Salary', 'Freelance', 'Investments', 'Business',
                     'Gift', 'Bonus', 'From Person', 'Other']


def _category_view(cat):
    return dict(id=cat.id, kind=cat.kind, parentId=cat.parent_id, name=cat.name)


def ensure_seeded(user_id):
    """Seed predefined top-level categories once per user/kind."""
    for kind, names in (('expense', PREDEFINED_EXPENSE), ('income', PREDEFINED_INCOME)):
        existing = {c.name for c in Category.query.filter_by(
            user_id=user_id, kind=kind, parent_id=None).all()}
        for name in names:
            if name not in existing:
                db.session.add(Category(user_id=user_id, kind=kind, parent_id=None, name=name))
    db.session.flush()


def find_category(user_id, kind, name, parent_id=None):
    """Locate (case-insensitive) or create a category by name."""
    if not isinstance(name, str) or not name.strip():
        return None
    cleaned = name.strip()
    found = Category.query.filter(
        Category.user_id == user_id, Category.kind == kind,
        Category.parent_id.is_(None) if parent_id is None else Category.parent_id == parent_id,
        db.func.lower(Category.name) == cleaned.lower()).first()
    if found is not None:
        return found
    created = Category(user_id=user_id, kind=kind, parent_id=parent_id, name=cleaned)
    db.session.add(created)
    db.session.flush()
    return created


def resolve_subcategory(user_id, kind, parent_name, subcategory_id=None, subcategory_name=None):
    """Validate/resolve the subcategory for a write. Returns
    (subcategory_id, subcategory_name) or (None, None). Raises
    ValueError on cross-user/mismatched references."""
    if subcategory_id in (None, ''):
        if subcategory_name in (None, ''):
            return None, None
        parent = find_category(user_id, kind, parent_name)
        child = find_category(user_id, kind, subcategory_name, parent_id=parent.id)
        return child.id, child.name
    if type(subcategory_id) is not int:
        raise ValueError('Choose a subcategory you own')
    child = Category.query.filter_by(id=subcategory_id, user_id=user_id, kind=kind).first()
    if child is None or child.parent_id is None:
        raise ValueError('Choose a subcategory you own')
    parent = Category.query.filter_by(id=child.parent_id, user_id=user_id).first()
    if parent is None:
        raise ValueError('Choose a subcategory you own')
    return child.id, child.name


def find_or_create_tag(user_id, name):
    cleaned = name.strip()
    tag = Tag.query.filter(Tag.user_id == user_id,
                           db.func.lower(Tag.name) == cleaned.lower()).first()
    if tag is None:
        tag = Tag(user_id=user_id, name=cleaned)
        db.session.add(tag)
        db.session.flush()
    return tag


def parse_tag_names(raw):
    """Accept list of strings or comma-separated string; normalize."""
    if raw in (None, ''):
        return []
    values = raw if isinstance(raw, list) else str(raw).split(',')
    names = []
    for value in values:
        if not isinstance(value, str):
            raise ValueError('Tags must be text')
        cleaned = value.strip().lower()
        if cleaned and cleaned not in names:
            if len(cleaned) > 50:
                raise ValueError('Tags are at most 50 characters')
            names.append(cleaned)
    if len(names) > 20:
        raise ValueError('At most 20 tags per entry')
    return names


def sync_entry_tags(user_id, model, link_model, entry_id, names):
    """Replace an entry's tag links with the given names (creates tag
    entities as needed). Caller flushed the entry already."""
    from models import TransactionTag, IncomeTag
    link_fk = TransactionTag.transaction_id if link_model is TransactionTag else IncomeTag.income_id
    existing = link_model.query.filter_by(**{link_fk.key: entry_id}).all()
    db.session.query(link_model).filter_by(**{link_fk.key: entry_id}).delete(synchronize_session=False)
    for name in names:
        tag = find_or_create_tag(user_id, name)
        db.session.add(link_model(**{link_fk.key: entry_id, 'tag_id': tag.id}))
    db.session.flush()


def tags_map(user_id, model, entry_ids):
    """Batch tag names per entry id (avoids N+1 in list payloads)."""
    if not entry_ids:
        return {}
    from models import IncomeTag, TransactionTag
    if model is Transaction:
        rows = (db.session.query(TransactionTag.transaction_id, Tag.name)
                .join(Tag, Tag.id == TransactionTag.tag_id)
                .filter(TransactionTag.transaction_id.in_(entry_ids), Tag.user_id == user_id).all())
    else:
        rows = (db.session.query(IncomeTag.income_id, Tag.name)
                .join(Tag, Tag.id == IncomeTag.tag_id)
                .filter(IncomeTag.income_id.in_(entry_ids), Tag.user_id == user_id).all())
    result = {}
    for entry_id, name in rows:
        result.setdefault(entry_id, []).append(name)
    return result


def subcategory_view(user_id, subcategory_id):
    if subcategory_id is None:
        return None
    sub = Category.query.filter_by(id=subcategory_id, user_id=user_id).first()
    return dict(id=sub.id, name=sub.name) if sub else None


def tags_for(user_id, model, entry_id):
    from models import IncomeTag, TransactionTag
    if model is Transaction:
        rows = (db.session.query(Tag).join(TransactionTag, TransactionTag.tag_id == Tag.id)
                .filter(TransactionTag.transaction_id == entry_id, Tag.user_id == user_id).all())
    else:
        rows = (db.session.query(Tag).join(IncomeTag, IncomeTag.tag_id == Tag.id)
                .filter(IncomeTag.income_id == entry_id, Tag.user_id == user_id).all())
    return [tag.name for tag in rows]


@taxonomy_bp.get('/categories')
@jwt_required()
def list_categories():
    user_id = get_jwt_identity()
    kind = request.args.get('kind', '')
    try:
        User.query.filter_by(id=user_id).with_for_update().first()
        ensure_seeded(user_id)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
    query = Category.query.filter_by(user_id=user_id)
    if kind:
        if kind not in ('expense', 'income'):
            return jsonify(error='Invalid category kind'), 400
        query = query.filter_by(kind=kind)
    # Phase 7: bounded — a user's taxonomy is small by nature, cap anyway.
    rows = query.order_by(Category.kind, Category.parent_id, Category.name).limit(500).all()
    return jsonify(categories=[_category_view(c) for c in rows])


@taxonomy_bp.post('/categories', defaults={'category_id': None})
@taxonomy_bp.put('/categories/<int:category_id>')
@jwt_required()
def save_category(category_id):
    user_id = get_jwt_identity()
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error='Expected a category object'), 400
    kind = data.get('kind', 'expense')
    if kind not in ('expense', 'income'):
        return jsonify(error='Choose a valid category kind'), 400
    name = data.get('name')
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 100:
        return jsonify(error='Enter a category name'), 400
    name = name.strip()
    parent_id = data.get('parentId')
    try:
        User.query.filter_by(id=user_id).with_for_update().first()
        ensure_seeded(user_id)
        if parent_id in (None, ''):
            parent_id = None
        elif type(parent_id) is not int:
            return jsonify(error='Choose a parent category you own'), 400
        else:
            parent = Category.query.filter_by(id=parent_id, user_id=user_id, kind=kind).first()
            if parent is None or parent.parent_id is not None:
                return jsonify(error='Choose a top-level parent category you own'), 400
        category = None
        if category_id is not None:
            category = Category.query.filter_by(id=category_id, user_id=user_id).first_or_404()
            # Rename-only PUTs (no parentId key) keep the existing
            # parent; only an explicitly different parentId is a move.
            if 'parentId' not in data:
                parent_id = category.parent_id
            elif category.parent_id != parent_id:
                db.session.rollback()
                return jsonify(error='Re-parenting is not supported; delete and recreate the category'), 409
            kind = data.get('kind', category.kind)
        duplicate = Category.query.filter(
            Category.user_id == user_id, Category.kind == kind,
            Category.parent_id.is_(None) if parent_id is None else Category.parent_id == parent_id,
            db.func.lower(Category.name) == name.lower())
        if category is not None:
            duplicate = duplicate.filter(Category.id != category.id)
        if duplicate.first():
            return jsonify(error='A category with this name already exists.'), 409
        is_new = category is None
        if is_new:
            category = Category(user_id=user_id, kind=kind, parent_id=parent_id, name=name)
            db.session.add(category)
        else:
            old_name = category.name
            category.kind, category.parent_id, category.name = kind, parent_id, name
            db.session.flush()
            if old_name != name and parent_id is None:
                # Rename propagation for top-level categories: rewrite
                # the denormalized category/source strings so budgets,
                # analytics and overview aggregates follow the new name.
                model = Transaction if kind == 'expense' else Income
                column = model.category if kind == 'expense' else model.source
                db.session.query(model).filter_by(user_id=user_id).filter(
                    db.func.lower(column) == old_name.lower()).update(
                    {column: name}, synchronize_session=False)
            # Subcategory renames need no rewrite: subcategory names are
            # resolved live from the entity in every payload.
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify(error='A category with this name already exists.'), 409
    return jsonify(_category_view(category)), 201 if is_new else 200


@taxonomy_bp.delete('/categories/<int:category_id>')
@jwt_required()
def delete_category(category_id):
    user_id = get_jwt_identity()
    try:
        User.query.filter_by(id=user_id).with_for_update().first()
        category = Category.query.filter_by(id=category_id, user_id=user_id).first_or_404()
        if Category.query.filter_by(parent_id=category.id).first():
            return jsonify(error='Delete its subcategories first.'), 409
        in_use = (Transaction.query.filter_by(user_id=user_id, subcategory_id=category.id).first()
                  or Income.query.filter_by(user_id=user_id, subcategory_id=category.id).first())
        if in_use:
            return jsonify(error='This subcategory is used by entries. Reassign them first.'), 409
        if category.parent_id is None:
            # Top-level delete would orphan denormalized strings; refuse
            # while entries reference the name (case-insensitive).
            model = Transaction if category.kind == 'expense' else Income
            column = model.category if category.kind == 'expense' else model.source
            used = db.session.query(model.id).filter_by(user_id=user_id).filter(
                db.func.lower(column) == category.name.lower()).first()
            if used:
                return jsonify(error='This category is used by entries. Rename or reassign them first.'), 409
        db.session.delete(category)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify(error='Category could not be deleted.'), 409
    return jsonify(message='Category deleted')


@taxonomy_bp.get('/tags')
@jwt_required()
def list_tags():
    user_id = get_jwt_identity()
    rows = Tag.query.filter_by(user_id=user_id).order_by(Tag.name).all()
    return jsonify(tags=[dict(id=t.id, name=t.name) for t in rows])


@taxonomy_bp.post('/tags')
@jwt_required()
def create_tag():
    user_id = get_jwt_identity()
    data = request.get_json()
    if not isinstance(data, dict) or not isinstance(data.get('name'), str) or not data['name'].strip():
        return jsonify(error='Enter a tag name'), 400
    names = parse_tag_names([data['name']])
    if not names:
        return jsonify(error='Enter a tag name'), 400
    try:
        User.query.filter_by(id=user_id).with_for_update().first()
        tag = find_or_create_tag(user_id, names[0])
        db.session.commit()
    except ValueError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 400
    return jsonify(id=tag.id, name=tag.name), 201


@taxonomy_bp.delete('/tags/<int:tag_id>')
@jwt_required()
def delete_tag(tag_id):
    user_id = get_jwt_identity()
    tag = Tag.query.filter_by(id=tag_id, user_id=user_id).first_or_404()
    db.session.delete(tag)  # link rows cascade
    db.session.commit()
    return jsonify(message='Tag deleted')
