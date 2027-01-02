"""Phase 6 (user decision 2026-12-12): preferences, sessions, backup/restore.

Bounded scope:
- Server preferences (theme/currency label/salary day/privacy/widgets/
  notifications). Currency is display-only; no FX conversion.
- Login sessions recorded per JWT jti at login; list + revoke others.
  Password reset revokes all sessions (existing password_version claim
  already invalidates tokens; rows are marked revoked for hygiene).
- Complete per-user JSON backup download; validated restore that
  replaces ONLY the caller's financial records atomically after a
  full-payload validation pass. Identity/password are never replaced.
  Restore requires X-Backup-Confirmed: download-first header from the
  client (the UI forces a fresh snapshot download before enabling it).
"""
import json
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from sqlalchemy.exc import IntegrityError
from accounts import assert_pocket_capacity

from flask import Blueprint, Response, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required, get_jwt

from extensions import db
from models import (Account, AccountTransfer, Achievement, Adjustment, AllocationTemplate,
                    AllocationTemplateRule, Budget, Category, CreditCard,
                    CreditCardPayment, EmiPlan, EntryChange, Income, IncomeAllocation,
                    IncomeAllocationLine, IncomeTag, Loan, LoanRepayment, LoginSession,
                    Notification, PlannedExpense, RevokedSession, SavingGoal,
                    SavingsPocket, Schedule, ScheduleOccurrence, Tag, Transaction,
                    TransactionTag, User, UserPreference)

ecosystem_bp = Blueprint('ecosystem', __name__)

BACKUP_VERSION = 1
RESTORE_TABLES_IN_DELETE_ORDER = [
    # Children before parents (FK-safe on MySQL; SQLite tests don't
    # enforce FKs but order keeps intent clear).
    IncomeAllocationLine, IncomeAllocation, AllocationTemplateRule,
    AllocationTemplate, EntryChange, ScheduleOccurrence, Schedule,
    PlannedExpense, TransactionTag, IncomeTag, CreditCardPayment, EmiPlan,
    LoanRepayment, AccountTransfer, Adjustment, Transaction, Income,
    SavingGoal, SavingsPocket, Budget, CreditCard, Loan, Tag, Category,
    Account, Notification, Achievement,
]
def _preference_view(pref):
    def _json_or_none(raw):
        if not raw:
            return None
        try:
            return json.loads(raw)
        except (TypeError, ValueError):
            return None
    return dict(
        theme=pref.theme, currency=pref.currency, salaryDay=pref.salary_day,
        privacyAllAmounts=bool(pref.privacy_all_amounts),
        dashboardWidgets=_json_or_none(pref.dashboard_widgets_json),
        notificationPrefs=_json_or_none(pref.notification_prefs_json))


def _get_or_create_preference(user_id):
    pref = UserPreference.query.filter_by(user_id=user_id).first()
    if pref is None:
        pref = UserPreference(user_id=user_id)
        db.session.add(pref)
        db.session.flush()
    return pref


@ecosystem_bp.get('/preferences')
@jwt_required()
def get_preferences():
    return jsonify(_read_preferences(get_jwt_identity()))


def _read_preferences(user_id):
    pref = UserPreference.query.filter_by(user_id=user_id).first()
    if pref is None:
        return dict(theme='light', currency='INR', salaryDay=None,
                       privacyAllAmounts=False, dashboardWidgets=None,
                       notificationPrefs=None)
    return _preference_view(pref)


@ecosystem_bp.put('/preferences')
@jwt_required()
def update_preferences():
    user_id = get_jwt_identity()
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error='Expected a preferences object'), 400
    theme = data.get('theme')
    if theme is not None and theme not in ('light', 'dark'):
        return jsonify(error='Theme must be light or dark'), 400
    currency = data.get('currency')
    if currency is not None and (not isinstance(currency, str)
                                  or not 1 <= len(currency.strip()) <= 8):
        return jsonify(error='Enter a currency label (max 8 characters)'), 400
    salary_day = data.get('salaryDay', None)
    if salary_day is not None and (type(salary_day) is not int or not 1 <= salary_day <= 28):
        return jsonify(error='Salary day must be between 1 and 28'), 400
    if 'privacyAllAmounts' in data and type(data['privacyAllAmounts']) is not bool:
        return jsonify(error='privacyAllAmounts must be true or false'), 400
    User.query.filter_by(id=user_id).with_for_update().first()
    pref = _get_or_create_preference(user_id)
    if theme is not None:
        pref.theme = theme
    if currency is not None:
        pref.currency = currency.strip()
    if 'salaryDay' in data:
        pref.salary_day = salary_day
    if 'privacyAllAmounts' in data:
        pref.privacy_all_amounts = data['privacyAllAmounts']
    if 'dashboardWidgets' in data:
        pref.dashboard_widgets_json = json.dumps(data['dashboardWidgets'])
    if 'notificationPrefs' in data:
        pref.notification_prefs_json = json.dumps(data['notificationPrefs'])
    db.session.commit()
    return jsonify(_preference_view(pref))


def record_login_session(user_id, access_token=None):
    """Called by login(): persist a session row for the new jti.

    The login route is not JWT-protected, so get_jwt() has no payload
    there (that was the Phase 6 gate failure: zero rows recorded).
    Decode the just-created token instead when one is passed."""
    payload = {}
    if access_token:
        try:
            from flask_jwt_extended import decode_token
            payload = decode_token(access_token)
        except Exception:
            payload = {}
    if not payload:
        try:
            payload = get_jwt()
        except Exception:
            payload = {}
    jti = payload.get('jti')
    if not jti:
        return
    row = LoginSession.query.filter_by(jti=jti).first()
    if row is None:
        db.session.add(LoginSession(
            jti=jti, user_id=user_id,
            user_agent=(request.headers.get('User-Agent') or '')[:300] or None,
            ip_address=request.remote_addr,
            expires_at=int(payload.get('exp', 0))))
        db.session.flush()


@ecosystem_bp.get('/sessions')
@jwt_required()
def list_sessions():
    user_id = get_jwt_identity()
    current_jti = get_jwt().get('jti')
    now = datetime.now(timezone.utc)
    from routes import apply_pagination
    try:
        rows = apply_pagination(LoginSession.query.filter_by(user_id=user_id)
            .filter(LoginSession.revoked_at.is_(None), LoginSession.expires_at > int(now.timestamp()))
            .order_by((LoginSession.jti == current_jti).desc(),
                      LoginSession.created_at.desc(), LoginSession.jti), default_limit=100).all()
    except ValueError as error:
        return jsonify(error=str(error)), 400
    sessions = []
    for row in rows:
        expires = row.expires_at
        expired = expires is not None and int(expires) < int(now.timestamp())
        if row.revoked_at is not None or expired:
            continue

        sessions.append(dict(
            jti=row.jti, current=row.jti == current_jti,
            userAgent=row.user_agent, ipAddress=row.ip_address,
            createdAt=row.created_at.isoformat() if row.created_at else None,
            expiresAt=expires, revoked=False, expired=False))
    return jsonify(sessions=sessions)


@ecosystem_bp.delete('/sessions/<string:jti>')
@jwt_required()
def revoke_session(jti):
    user_id = get_jwt_identity()
    if jti == get_jwt().get('jti'):
        return jsonify(error='Sign out instead of revoking the current session here'), 400
    row = LoginSession.query.filter_by(jti=jti, user_id=user_id).first_or_404()
    if row.revoked_at is None:
        row.revoked_at = datetime.now(timezone.utc)
        db.session.merge(RevokedSession(jti=row.jti, expires_at=row.expires_at))
        db.session.commit()
    return jsonify(message='Session revoked')


def revoke_all_sessions(user_id, keep_jti=None):
    """Mark every login session revoked (used on password change/reset)."""
    rows = LoginSession.query.filter_by(user_id=user_id).all()
    now = datetime.now(timezone.utc)
    for row in rows:
        if keep_jti and row.jti == keep_jti:
            continue
        if row.revoked_at is None:
            row.revoked_at = now
            db.session.merge(RevokedSession(jti=row.jti, expires_at=row.expires_at))
    db.session.flush()


# --- Backup / restore -------------------------------------------------------

def _serialize_value(value):
    if isinstance(value, Decimal):
        return format(value, 'f')
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def _row_to_dict(row, skip=()):
    return {col.name: _serialize_value(getattr(row, col.name))
            for col in row.__table__.columns if col.name not in skip}


def _user_tables(user_id):
    """All user-owned rows grouped by table name (backup payload)."""
    models = [Account, AccountTransfer, Adjustment, AllocationTemplate,
              AllocationTemplateRule, Budget, Category, CreditCard,
              CreditCardPayment, EmiPlan, EntryChange, Income,
              IncomeAllocation, IncomeAllocationLine, IncomeTag, Loan,
              LoanRepayment, Notification, Achievement, PlannedExpense,
              SavingsPocket, Schedule, ScheduleOccurrence, Tag, Transaction,
              TransactionTag]
    payload = {}
    for model in models:
        if model in (ScheduleOccurrence,):
            rows = (db.session.query(model)
                    .join(Schedule, Schedule.id == model.schedule_id)
                    .filter(Schedule.user_id == user_id).all())
        elif model in (AllocationTemplateRule, IncomeAllocationLine):
            fk = 'template_id' if model is AllocationTemplateRule else 'allocation_id'
            parent = AllocationTemplate if model is AllocationTemplateRule else IncomeAllocation
            rows = (db.session.query(model)
                    .join(parent, getattr(parent, 'id') == getattr(model, fk))
                    .filter(parent.user_id == user_id).all())
        elif model in (TransactionTag, IncomeTag):
            fk = 'transaction_id' if model is TransactionTag else 'income_id'
            parent = Transaction if model is TransactionTag else Income
            rows = (db.session.query(model)
                    .join(parent, parent.id == getattr(model, fk))
                    .filter(parent.user_id == user_id).all())
        elif model is EmiPlan:
            rows = (db.session.query(model)
                    .join(Transaction, Transaction.id == model.transaction_id)
                    .filter(Transaction.user_id == user_id).all())
        else:
            rows = model.query.filter_by(user_id=user_id).all()
        payload[model.__tablename__] = [_row_to_dict(r) for r in rows]
    payload['saving_goals'] = [_row_to_dict(g) for g in
                               SavingGoal.query.filter_by(user_id=user_id).all()]
    return payload


@ecosystem_bp.get('/backup/export')
@jwt_required()
def export_backup():
    user_id = get_jwt_identity()
    payload = dict(
        format='SpendSmartBackup', version=BACKUP_VERSION,
        exportedAt=datetime.now(timezone.utc).isoformat(),
        preferences=_read_preferences(user_id),
        tables=_user_tables(user_id))
    body = json.dumps(payload)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    return Response(body, mimetype='application/json',
                    headers={'Content-Disposition':
                             f'attachment; filename="spendsmart-backup-{stamp}.json"'})


def _restore_value(column, value):
    if value is None:
        if not column.nullable:
            raise ValueError
        return None
    kind = column.type
    if isinstance(kind, db.Numeric):
        if not isinstance(value, (str, int)):
            raise ValueError
        number = Decimal(value)
        if (not number.is_finite() or number.adjusted() >= kind.precision - kind.scale
                or number.as_tuple().exponent < -kind.scale):
            raise ValueError
        return number
    if isinstance(kind, db.DateTime):
        return datetime.fromisoformat(value)
    if isinstance(kind, db.Date):
        return date.fromisoformat(value)
    if isinstance(kind, db.Integer):
        if type(value) is not int or not -(2**31) <= value < 2**31:
            raise ValueError
        if (column.primary_key or column.foreign_keys) and value <= 0:
            raise ValueError
    if isinstance(kind, db.Boolean) and type(value) is not bool:
        raise ValueError
    if isinstance(kind, db.String) and (not isinstance(value, str)
                                       or (kind.length and len(value) > kind.length)):
        raise ValueError
    return value


def _validate_backup(payload, user_id):
    """Validate and convert the complete export before any database changes."""
    if (not isinstance(payload, dict) or payload.get('format') != 'SpendSmartBackup'
            or payload.get('version') != BACKUP_VERSION):
        return ['Unrecognized backup format or version']
    prefs = payload.get('preferences')
    if not isinstance(prefs, dict):
        return ['Missing preferences']
    salary_day = prefs.get('salaryDay')
    currency = prefs.get('currency')
    if (prefs.get('theme') not in ('light', 'dark')
            or not isinstance(currency, str) or not 1 <= len(currency.strip()) <= 8
            or type(prefs.get('privacyAllAmounts')) is not bool
            or (salary_day is not None and (type(salary_day) is not int or not 1 <= salary_day <= 28))):
        return ['Invalid preferences']
    tables = payload.get('tables')
    models = {m.__tablename__: m for m in RESTORE_TABLES_IN_DELETE_ORDER}
    if not isinstance(tables, dict) or set(tables) != set(models):
        return ['Backup must contain the complete set of financial tables']
    ids = {}
    for name, model in models.items():
        table = model.__table__
        if not isinstance(tables[name], list):
            return [f'{name} must be a list']
        keys = set()
        ids[name] = set()
        for row in tables[name]:
            if isinstance(row, dict):
                if name == 'planned_expenses':
                    for column in ('card_id', 'card_payment_id', 'bill_date'):
                        row.setdefault(column, None)
                elif name == 'transactions':
                    row.setdefault('loan_fee_id', None)
                elif name == 'credit_cards':
                    row.setdefault('pay_later', False)
            if not isinstance(row, dict) or set(row) != set(table.columns.keys()):
                return [f'Invalid or incomplete row in {name}']
            if 'user_id' in row and str(row['user_id']) != str(user_id):
                return ['Backup belongs to another account']
            for column in table.columns:
                if column.computed is not None:
                    continue
                try:
                    row[column.name] = _restore_value(column, row[column.name])
                except (ValueError, TypeError, InvalidOperation, OverflowError):
                    return [f'Invalid {name}.{column.name}']
            key = tuple(row[c.name] for c in table.primary_key)
            if key in keys:
                return [f'Duplicate record in {name}']
            keys.add(key)
            if 'id' in row:
                ids[name].add(row['id'])
    for name, model in models.items():
        for fk in model.__table__.foreign_keys:
            target = fk.column.table.name
            if target == 'users':
                continue
            for row in tables[name]:
                reference = row[fk.parent.name]
                if reference is not None and reference not in ids[target]:
                    return [f'Missing reference for {name}.{fk.parent.name}']
    payments = {p['id']: p for p in tables['credit_card_payments']}
    linked = set()
    pending_cards = set()
    for plan in tables['planned_expenses']:
        payment_id = plan['card_payment_id']
        if plan['card_id'] is not None:
            if plan['account_id'] is None or plan['status'] not in ('planned', 'confirmed', 'cancelled'):
                return ['Invalid card plan']
            if plan['status'] == 'planned':
                if plan['card_id'] in pending_cards:
                    return ['Duplicate active card payment plan']
                pending_cards.add(plan['card_id'])
            if plan['transaction_id'] is not None or (plan['status'] == 'confirmed') != (payment_id is not None):
                return ['Invalid card plan status or purchase link']
        elif plan['bill_date'] is not None or payment_id is not None:
            return ['Card plan is missing its card']
        if payment_id is not None:
            payment = payments[payment_id]
            if payment_id in linked or payment['date'] != plan['planned_date'] or any(payment[key] != plan[key] for key in ('card_id', 'account_id', 'amount')):
                return ['Inconsistent card settlement']
            linked.add(payment_id)
    return []


@ecosystem_bp.post('/backup/restore')
@jwt_required()
def restore_backup():
    """Validated replace of ONLY the caller's records.

    Requires header X-Backup-Confirmed: download-first (the UI forces a
    fresh export before enabling restore). Validation runs to
    completion before anything is deleted; the replace itself is one
    transaction — any failure rolls back to the pre-restore state."""
    if request.headers.get('X-Backup-Confirmed') != 'download-first':
        return jsonify(error='Download a fresh backup first, then confirm the restore'), 400
    user_id = get_jwt_identity()
    payload = request.get_json(silent=True)
    errors = _validate_backup(payload, user_id)
    if errors:
        return jsonify(error='Backup validation failed; nothing was changed.',
                       details=errors[:20]), 400
    # Lock the user row (standard order) for the whole replace.
    User.query.filter_by(id=user_id).with_for_update().first()
    try:
        tables = payload['tables']
        # Delete children-first.
        for model in RESTORE_TABLES_IN_DELETE_ORDER:
            name = model.__tablename__
            if model is Transaction:
                Transaction.query.filter_by(user_id=user_id).filter(Transaction.refund_of.isnot(None)).delete(synchronize_session=False)
            if model is EntryChange:
                EntryChange.query.filter_by(user_id=user_id).filter(EntryChange.undoes_change_id.isnot(None)).delete(synchronize_session=False)
            if model is ScheduleOccurrence:
                db.session.query(model).filter(
                    model.schedule_id.in_(
                        db.session.query(Schedule.id).filter_by(user_id=user_id))).delete(
                    synchronize_session=False)
            elif model in (AllocationTemplateRule, IncomeAllocationLine, TransactionTag, IncomeTag):
                # scoped via parent joins handled by cascade from parents;
                # explicit scope delete for safety:
                if model is AllocationTemplateRule:
                    db.session.query(model).filter(model.template_id.in_(
                        db.session.query(AllocationTemplate.id).filter_by(user_id=user_id))).delete(synchronize_session=False)
                elif model is IncomeAllocationLine:
                    db.session.query(model).filter(model.allocation_id.in_(
                        db.session.query(IncomeAllocation.id).filter_by(user_id=user_id))).delete(synchronize_session=False)
                elif model is TransactionTag:
                    db.session.query(model).filter(model.transaction_id.in_(
                        db.session.query(Transaction.id).filter_by(user_id=user_id))).delete(synchronize_session=False)
                else:
                    db.session.query(model).filter(model.income_id.in_(
                        db.session.query(Income.id).filter_by(user_id=user_id))).delete(synchronize_session=False)
            elif model is EmiPlan:
                db.session.query(model).filter(model.transaction_id.in_(
                    db.session.query(Transaction.id).filter_by(user_id=user_id))).delete(synchronize_session=False)
            else:
                db.session.query(model).filter_by(user_id=user_id).delete(synchronize_session=False)
        db.session.flush()
        counts = {}
        for model in reversed(RESTORE_TABLES_IN_DELETE_ORDER):
            table = model.__table__
            rows = tables[table.name]
            # Parents precede refunds, undo records and subcategories.
            parent = {Transaction: 'refund_of', EntryChange: 'undoes_change_id',
                      Category: 'parent_id'}.get(model)
            if parent:
                rows.sort(key=lambda row: row[parent] is not None)
                roots = {row['id'] for row in rows if row[parent] is None}
                if any(row[parent] is not None and row[parent] not in roots for row in rows):
                    raise ValueError('Invalid nested reference')
            for row in rows:
                values = {c.name: row[c.name] for c in table.columns if c.computed is None}
                db.session.add(model(**values))
            counts[table.name] = len(rows)
            db.session.flush()
        for account_id in {row['account_id'] for row in tables['savings_pockets']}:
            assert_pocket_capacity(user_id, account_id)
        prefs = payload['preferences']
        pref = _get_or_create_preference(user_id)
        pref.theme = prefs['theme']
        pref.currency = prefs['currency'].strip()
        pref.salary_day = prefs.get('salaryDay')
        pref.privacy_all_amounts = prefs['privacyAllAmounts']
        pref.dashboard_widgets_json = json.dumps(prefs.get('dashboardWidgets'))
        pref.notification_prefs_json = json.dumps(prefs.get('notificationPrefs'))
        db.session.commit()
    except (ValueError, IntegrityError):
        db.session.rollback()
        return jsonify(error='Invalid financial records or links. Nothing was changed.'), 400
    except Exception:
        db.session.rollback()
        return jsonify(error='Restore failed; no records were changed'), 500
    return jsonify(message='Backup restored', counts=counts)
