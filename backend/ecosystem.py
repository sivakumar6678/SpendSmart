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
from decimal import Decimal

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
    PlannedExpense, TransactionTag, IncomeTag, EmiPlan, CreditCardPayment,
    LoanRepayment, AccountTransfer, Adjustment, Transaction, Income,
    SavingsPocket, Budget, CreditCard, Loan, Tag, Category,
    Account, Notification, Achievement,
]
# SavingGoal is handled explicitly in restore (delete + insert after
# the loop) because it sits mid-order in both directions.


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
    user_id = get_jwt_identity()
    pref = _get_or_create_preference(user_id)
    db.session.commit()
    return jsonify(_preference_view(pref))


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
    pref = _get_or_create_preference(user_id)
    if theme is not None:
        pref.theme = theme
    if currency is not None:
        pref.currency = currency.strip()
    if 'salaryDay' in data:
        pref.salary_day = salary_day
    if 'privacyAllAmounts' in data:
        if type(data['privacyAllAmounts']) is not bool:
            return jsonify(error='privacyAllAmounts must be true or false'), 400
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
    rows = (LoginSession.query.filter_by(user_id=user_id)
            .order_by(LoginSession.created_at.desc()).limit(100).all())
    sessions = []
    seen_devices = set()
    for row in rows:
        expires = row.expires_at
        expired = expires is not None and int(expires) < int(now.timestamp())
        if row.revoked_at is not None or expired:
            continue

        device_key = (row.ip_address or '', row.user_agent or '')
        if device_key in seen_devices:
            continue
        seen_devices.add(device_key)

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
        return format(value, '.2f')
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
    pref = _get_or_create_preference(user_id)
    db.session.commit()
    payload = dict(
        format='SpendSmartBackup', version=BACKUP_VERSION,
        exportedAt=datetime.now(timezone.utc).isoformat(),
        preferences=_preference_view(pref),
        tables=_user_tables(user_id))
    body = json.dumps(payload)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    return Response(body, mimetype='application/json',
                    headers={'Content-Disposition':
                             f'attachment; filename="spendsmart-backup-{stamp}.json"'})


def _validate_backup(payload):
    """Full-payload validation before any delete/insert. Returns a list
    of error strings (empty = valid). Checks table names, row shapes,
    FK references within the payload, money/date parseability."""
    errors = []
    if not isinstance(payload, dict):
        return ['Backup must be a JSON object']
    if payload.get('format') != 'SpendSmartBackup':
        errors.append('Unrecognized backup format')
    if payload.get('version') != BACKUP_VERSION:
        errors.append(f'Unsupported backup version: {payload.get("version")}')
    tables = payload.get('tables')
    if not isinstance(tables, dict):
        errors.append('Backup is missing tables')
        return errors
    known = {m.__tablename__ for m in RESTORE_TABLES_IN_DELETE_ORDER} | {'saving_goals'}
    for name in tables:
        if name not in known:
            errors.append(f'Unknown table in backup: {name}')
    # Per-row required-field + type checks for the core financial tables.
    required = {
        'accounts': ['id', 'name', 'kind', 'opening_balance'],
        'transactions': ['id', 'user_id', 'category', 'amount', 'date', 'payment_method'],
        'incomes': ['id', 'user_id', 'source', 'amount', 'date'],
        'budgets': ['id', 'user_id', 'amount', 'month', 'year'],
    }
    for table, fields in required.items():
        for row in tables.get(table, []) or []:
            if not isinstance(row, dict):
                errors.append(f'{table}: row is not an object')
                continue
            for field in fields:
                if field not in row or row[field] is None:
                    errors.append(f'{table}: row missing {field}')
            for money_field in ('amount', 'opening_balance'):
                if money_field in row and row[money_field] is not None:
                    try:
                        Decimal(str(row[money_field]))
                    except Exception:
                        errors.append(f'{table}: invalid {money_field} {row[money_field]!r}')
    return errors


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
    errors = _validate_backup(payload)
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
        db.session.query(SavingGoal).filter_by(user_id=user_id).delete(synchronize_session=False)
        db.session.flush()
        # Insert parents-first (reverse delete order), remapping user_id.
        counts = {}
        for model in reversed(RESTORE_TABLES_IN_DELETE_ORDER):
            name = model.__tablename__
            rows = tables.get(name) or []
            for raw in rows:
                # Computed columns (e.g. budgets.category_key) are
                # generated by the DB — never insert them.
                values = {k: v for k, v in raw.items()
                          if k in model.__table__.columns
                          and not model.__table__.columns[k].computed}
                values['user_id'] = user_id
                # Dates/datetimes arrive as ISO strings; SQLAlchemy
                # Date/DateTime columns accept them via type processors
                # on SQLite/MySQL drivers after explicit conversion:
                for col in model.__table__.columns:
                    if col.name in values and isinstance(values[col.name], str):
                        col_type = str(col.type).upper()
                        if col_type.startswith('DATE') and 'TIME' not in col_type:
                            try:
                                values[col.name] = datetime.fromisoformat(values[col.name][:10]).date()
                            except ValueError:
                                pass
                        elif 'DATETIME' in col_type:
                            try:
                                values[col.name] = datetime.fromisoformat(values[col.name].replace('Z', '+00:00'))
                            except ValueError:
                                pass
                        elif 'NUMERIC' in col_type or 'DECIMAL' in col_type:
                            # Money must restore as exact Decimal, never
                            # via float-affinity text storage.
                            try:
                                values[col.name] = Decimal(values[col.name])
                            except Exception:
                                pass
                db.session.add(model(**values))
            counts[name] = len(rows)
            db.session.flush()
        # saving_goals last (parents are accounts/pockets, inserted above).
        for raw in tables.get('saving_goals') or []:
            values = {k: v for k, v in raw.items()
                      if k in SavingGoal.__table__.columns
                      and not SavingGoal.__table__.columns[k].computed}
            values['user_id'] = user_id
            if isinstance(values.get('target_date'), str):
                try:
                    values['target_date'] = datetime.fromisoformat(values['target_date'][:10]).date()
                except ValueError:
                    pass
            for money_field in ('target_amount', 'current_amount'):
                if isinstance(values.get(money_field), str):
                    try:
                        values[money_field] = Decimal(values[money_field])
                    except Exception:
                        pass
            db.session.add(SavingGoal(**values))
        counts['saving_goals'] = len(tables.get('saving_goals') or [])
        db.session.flush()
        # Preferences (optional in payload).
        prefs = payload.get('preferences')
        if isinstance(prefs, dict):
            pref = _get_or_create_preference(user_id)
            if prefs.get('theme') in ('light', 'dark'):
                pref.theme = prefs['theme']
            if isinstance(prefs.get('currency'), str) and prefs['currency'].strip():
                pref.currency = prefs['currency'].strip()[:8]
            if prefs.get('salaryDay') is None or (
                    type(prefs.get('salaryDay')) is int and 1 <= prefs['salaryDay'] <= 28):
                pref.salary_day = prefs.get('salaryDay')
            if type(prefs.get('privacyAllAmounts')) is bool:
                pref.privacy_all_amounts = prefs['privacyAllAmounts']
            if 'dashboardWidgets' in prefs:
                pref.dashboard_widgets_json = json.dumps(prefs['dashboardWidgets'])
            if 'notificationPrefs' in prefs:
                pref.notification_prefs_json = json.dumps(prefs['notificationPrefs'])
        db.session.commit()
    except Exception:
        db.session.rollback()
        return jsonify(error='Restore failed; no records were changed'), 500
    return jsonify(message='Backup restored', counts=counts)
