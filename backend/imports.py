"""Phase 6 (user decision 2026-12-12): CSV import with preview + dedup.

Flow: POST /imports/preview (multipart file) → per-row validation +
duplicate detection against existing entries (same user, date, amount,
category/source, notes). POST /imports/confirm re-validates the exact
rows and inserts non-duplicates in one transaction per row batch under
the user-row lock, through the same audited paths as manual entry
(record_change + pocket capacity for expenses). Duplicates are SKIPPED
and counted — never silently merged or double-posted. XLSX deferred.
"""
import csv
import io
from datetime import date
from decimal import Decimal, InvalidOperation

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from accounts import PocketCapacityError, assert_pocket_capacity
from entry_changes import record_change, snapshot
from extensions import db
from models import Account, Income, Transaction, User
from money import positive_amount

imports_bp = Blueprint('imports', __name__)
MAX_ROWS = 5000
REQUIRED_COLUMNS = {'date', 'kind', 'category', 'amount'}


def _parse_csv(raw_bytes):
    try:
        text = raw_bytes.decode('utf-8-sig')
    except UnicodeDecodeError:
        return None, 'File must be UTF-8 CSV'
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        return None, 'CSV has no header row'
    headers = {(h or '').strip().lower() for h in reader.fieldnames}
    if len(headers) != len(reader.fieldnames) or '' in headers:
        return None, 'CSV headers must be unique and nonempty'
    if not REQUIRED_COLUMNS.issubset(headers):
        return None, (f'CSV needs columns: {", ".join(sorted(REQUIRED_COLUMNS))} '
                     '(category holds source for income rows)')
    rows = []
    for index, raw in enumerate(reader, start=2):  # line numbers incl. header
        if index > MAX_ROWS + 1:
            return None, f'CSV exceeds the {MAX_ROWS} row limit'
        row = {(k or '').strip().lower(): (v.strip() if isinstance(v, str) else v)
               for k, v in raw.items()}
        if None in raw:
            return None, f'CSV line {index} has more values than headers'
        if not any(row.values()):
            continue  # blank lines skipped, not errors
        rows.append((index, row))
    return rows, None


def _validate_row(user_id, accounts_by_name, line, row):
    """Returns (normalized_dict | None, error | None)."""
    try:
        for key in ('kind', 'date', 'category', 'source', 'payment_method',
                    'paymentMethod', 'notes', 'account_name', 'account'):
            if row.get(key) is not None and not isinstance(row[key], str):
                return None, f'{key} must be text'
        kind = (row.get('kind') or '').lower()
        if kind not in ('expense', 'income'):
            return None, 'kind must be expense or income'
        entry_date = date.fromisoformat(row.get('date') or '')
        category = (row.get('category') or row.get('source') or '').strip()
        if not category or len(category) > 100:
            return None, 'category is required (maximum 100 characters)'
        amount = positive_amount(row.get('amount'))
        payment_method = (row.get('payment_method') or row.get('paymentMethod')
                          or ('Cash' if kind == 'expense' else 'Bank Transfer')).strip()
        notes = (row.get('notes') or '').strip() or None
        if not payment_method or len(payment_method) > 50:
            return None, 'payment method is required (maximum 50 characters)'
        if notes and len(notes) > 255:
            return None, 'notes must be at most 255 characters'
        account_id = None
        if row.get('accountId') is not None:
            account_id = row['accountId']
            if type(account_id) is not int or account_id not in accounts_by_name.values():
                return None, 'Unknown account'
        account_name = (row.get('account_name') or row.get('account') or '').strip()
        if account_name:
            named_id = accounts_by_name.get(account_name.lower())
            if named_id is None:
                return None, f'Unknown account: {account_name}'
            if account_id is not None and account_id != named_id:
                return None, 'Account name and accountId do not match'
            account_id = named_id
        return dict(line=line, kind=kind, date=entry_date.isoformat(), category=category,
                    amount=str(amount), paymentMethod=payment_method,
                    notes=notes, accountId=account_id), None
    except (TypeError, ValueError, InvalidOperation):
        return None, 'Invalid date or amount'


def _is_duplicate(user_id, normalized):
    model = Transaction if normalized['kind'] == 'expense' else Income
    label = model.category if normalized['kind'] == 'expense' else model.source
    query = model.query.filter_by(
        user_id=user_id, date=date.fromisoformat(normalized['date']),
        amount=Decimal(normalized['amount']),
        account_id=normalized['accountId'],
        payment_method=normalized['paymentMethod'],
        **{label.key: normalized['category']}).filter(
            db.func.coalesce(model.notes, '') == (normalized['notes'] or ''))
    if model is Transaction:
        query = query.filter(Transaction.refund_of.is_(None), Transaction.card_id.is_(None))
    return query.first() is not None


def _preview_rows(user_id, rows):
    accounts_by_name = {a.name.lower(): a.id for a in
                        Account.query.filter_by(user_id=user_id).all()}
    results = []
    seen_keys = set()
    for line, row in rows:
        normalized, error = _validate_row(user_id, accounts_by_name, line, row)
        if error:
            results.append(dict(line=line, status='error', error=error))
            continue
        key = (normalized['kind'], normalized['date'], normalized['amount'],
               normalized['category'], normalized.get('notes'),
               normalized['accountId'], normalized['paymentMethod'])
        if key in seen_keys or _is_duplicate(user_id, normalized):
            results.append(dict(line=line, status='duplicate', row=normalized))
        else:
            seen_keys.add(key)
            results.append(dict(line=line, status='new', row=normalized))
    return results


@imports_bp.post('/imports/preview')
@jwt_required()
def preview_import():
    user_id = get_jwt_identity()
    upload = request.files.get('file')
    if upload is None:
        return jsonify(error='Attach a CSV file under "file"'), 400
    rows, error = _parse_csv(upload.read())
    if error:
        return jsonify(error=error), 400
    results = _preview_rows(user_id, rows)
    counts = {status: sum(1 for r in results if r['status'] == status)
              for status in ('new', 'duplicate', 'error')}
    return jsonify(rows=results, counts=counts)


@imports_bp.post('/imports/confirm')
@jwt_required()
def confirm_import():
    """Insert the previewed 'new' rows. Client resubmits the normalized
    rows from preview; everything is re-validated and re-deduplicated
    server-side, then written under the user lock with audit +
    pocket-capacity proofs. Any capacity breach aborts the whole batch
    (atomic) — partial imports never happen silently."""
    user_id = get_jwt_identity()
    data = request.get_json()
    if not isinstance(data, dict) or not isinstance(data.get('rows'), list):
        return jsonify(error='Expected {rows: [...]} from the preview'), 400
    if len(data['rows']) > MAX_ROWS:
        return jsonify(error=f'At most {MAX_ROWS} rows per import'), 400
    try:
        User.query.filter_by(id=user_id).with_for_update().first()
        accounts_by_name = {a.name.lower(): a.id for a in
                            Account.query.filter_by(user_id=user_id).all()}
        inserted = {'expense': 0, 'income': 0}
        skipped_duplicates = 0
        errors = []
        for raw in data['rows']:
            if not isinstance(raw, dict):
                errors.append('Row is not an object')
                continue
            normalized, error = _validate_row(user_id, accounts_by_name,
                                              raw.get('line', 0), raw)
            if error:
                errors.append(error)
                continue
            if _is_duplicate(user_id, normalized):
                skipped_duplicates += 1
                continue
            entry_date = date.fromisoformat(normalized['date'])
            if normalized['kind'] == 'expense':
                entry = Transaction(
                    user_id=user_id, account_id=normalized['accountId'],
                    category=normalized['category'],
                    amount=Decimal(normalized['amount']), date=entry_date,
                    payment_method=normalized['paymentMethod'],
                    notes=normalized['notes'])
                db.session.add(entry)
                db.session.flush()
                record_change(user_id, 'expense', entry.id, 'create', None,
                              snapshot(entry, 'expense'))
                assert_pocket_capacity(user_id, entry.account_id, entry_date)
            else:
                entry = Income(
                    user_id=user_id, account_id=normalized['accountId'],
                    source=normalized['category'],
                    amount=Decimal(normalized['amount']), date=entry_date,
                    payment_method=normalized['paymentMethod'],
                    notes=normalized['notes'])
                db.session.add(entry)
                db.session.flush()
                record_change(user_id, 'income', entry.id, 'create', None,
                              snapshot(entry, 'income'))
            inserted[normalized['kind']] += 1
        if errors:
            db.session.rollback()
            return jsonify(error='Import aborted; nothing was written', errors=errors), 400
        db.session.commit()
    except PocketCapacityError as error:
        db.session.rollback()
        return jsonify(error=f'Import aborted; nothing was written. {error}'), 409
    except Exception:
        db.session.rollback()
        return jsonify(error='Import failed; nothing was written'), 500
    return jsonify(inserted=inserted, skippedDuplicates=skipped_duplicates,
                   errors=errors)
