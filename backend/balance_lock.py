"""Require a separate, short-lived grant for all private data when PIN is enabled."""
import hashlib
import re
import secrets
import time

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt, get_jwt_identity, jwt_required, verify_jwt_in_request

from extensions import bcrypt, db
from models import BalancePin, User

pin = Blueprint('balance_pin', __name__)
IDLE_TIMEOUT_MINUTES = 5
PUBLIC = {'api.login', 'api.logout', 'api.signup', 'api.request_password_recovery',
          'api.reset_password', 'api.session_status', 'api.reauthenticate_for_pin_reset'}


def _digest(grant):
    return hashlib.sha256((get_jwt()['jti'] + ':' + grant).encode()).hexdigest()


def _valid(row):
    grant = request.headers.get('X-Balance-Grant', '')
    return bool(row.grant_hash and grant and row.expires > time.time()
                and secrets.compare_digest(row.grant_hash, _digest(grant)))


def _locked():
    return jsonify(error='Unlock with your balance PIN', balanceLocked=True), 423


def register_balance_lock(app):
    app.register_blueprint(pin, url_prefix='/api/pin')

    @app.before_request
    def check_balance_access():
        if (request.method == 'OPTIONS' or not request.endpoint or not request.blueprint
                or request.blueprint == pin.name or request.endpoint in PUBLIC):
            return
        verify_jwt_in_request()
        row = db.session.get(BalancePin, get_jwt_identity())
        if row and not _valid(row):
            return _locked()


@pin.get('/status')
@jwt_required()
def status():
    row = db.session.get(BalancePin, get_jwt_identity())
    return jsonify(enabled=bool(row), minutes=IDLE_TIMEOUT_MINUTES,
                   locked=bool(row and not _valid(row)))


def _owner():
    user = User.query.filter_by(id=get_jwt_identity()).populate_existing().with_for_update().one()
    return user, BalancePin.query.filter_by(user_id=user.id).with_for_update().first()


@pin.post('/configure')
@jwt_required()
def configure():
    user, row = _owner()
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error='Enter your account password and PIN settings'), 400
    password = data.get('password')
    if (not isinstance(password, str) or not 1 <= len(password.encode()) <= 72
            or not user.check_password(password)):
        return jsonify(error='Account password is incorrect'), 403
    action = data.get('action')
    if action == 'remove':
        if row:
            db.session.delete(row)
        db.session.commit()
        return jsonify(enabled=False)
    if action not in ('setup', 'change', 'reset') or (action == 'setup') == bool(row):
        return jsonify(error='PIN configuration changed. Refresh and try again.'), 409
    if action == 'change' and not _valid(row):
        return _locked()
    value, minutes = data.get('pin'), data.get('minutes', 5)
    if not isinstance(value, str) or not re.fullmatch('[0-9]{6,12}', value):
        return jsonify(error='Choose a PIN of 6 to 12 digits'), 400
    if type(minutes) is not int or not 1 <= minutes <= 60:
        return jsonify(error='Choose an inactivity timeout between 1 and 60 minutes'), 400
    row = row or BalancePin(user_id=user.id)
    row.pin_hash = bcrypt.generate_password_hash(value).decode()
    row.minutes = IDLE_TIMEOUT_MINUTES
    row.grant_hash = None
    row.failures = row.blocked_until = row.expires = 0
    db.session.add(row)
    db.session.commit()
    return jsonify(enabled=True, minutes=minutes, locked=True)


@pin.post('/unlock')
@jwt_required()
def unlock():
    _, row = _owner()
    if not row:
        return jsonify(error='PIN is disabled. Reload to continue.'), 409
    now = int(time.time())
    if row.blocked_until > now:
        return jsonify(error='Too many attempts. Try again later.'), 429, {'Retry-After': str(row.blocked_until - now)}
    data = request.get_json(silent=True)
    value = data.get('pin') if isinstance(data, dict) else None
    if (not isinstance(value, str) or not re.fullmatch('[0-9]{6,12}', value)
            or not bcrypt.check_password_hash(row.pin_hash, value)):
        row.failures += 1
        if row.failures >= 5:
            row.blocked_until = now + 300
            row.failures = 0
            row.grant_hash = None
            db.session.commit()
            return jsonify(error='Too many attempts. Try again in five minutes.'), 429, {'Retry-After': '300'}
        db.session.commit()
        return jsonify(error='Incorrect PIN'), 403
    grant = secrets.token_urlsafe(32)
    row.failures = row.blocked_until = 0
    row.grant_hash = _digest(grant)
    row.expires = now + IDLE_TIMEOUT_MINUTES * 60
    db.session.commit()
    return jsonify(grant=grant, minutes=IDLE_TIMEOUT_MINUTES)


@pin.post('/activity')
@pin.post('/lock')
@jwt_required()
def activity():
    _, row = _owner()
    if not row or not _valid(row):
        return _locked()
    if request.path.endswith('/lock'):
        row.grant_hash = None
        row.expires = 0
    else:
        row.expires = int(time.time()) + IDLE_TIMEOUT_MINUTES * 60
    db.session.commit()
    return jsonify(ok=True)
