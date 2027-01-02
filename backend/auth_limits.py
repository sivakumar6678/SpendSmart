"""Auth throttling (AUDIT-R3, user decision 2026-12-12).

Limits are enforced in MySQL (`auth_attempts`) so they hold across
workers and restarts. The in-memory OrderedDict remains as a cheap
pre-filter within a single process; the DB count is authoritative
whenever the table is reachable. If the DB is unavailable the
in-memory limiter alone applies (fail-open to local limits rather
than locking everyone out during an outage — documented tradeoff).

Table: (ip, endpoint, window_start_epoch, count) PK(ip, endpoint,
window_start_epoch). The window start is the epoch minute bucket
aligned like the previous in-memory sliding window approximation:
attempts in the current 60s bucket count; the previous bucket is
ignored (fixed-window semantics, simpler and race-safe via upsert).
"""
from collections import OrderedDict
from threading import Lock
from time import monotonic, time

from flask import jsonify, request
from sqlalchemy import text

from extensions import db

LIMITS = {'balance_pin.configure': 5, 'api.reauthenticate_for_pin_reset': 5, 'api.login': 20, 'api.signup': 10, 'api.reset_password': 10,
          'api.request_password_recovery': 5}
WINDOW = 60


def _db_count_and_increment(key_ip, endpoint, limit):
    """Atomically increment the fixed-window counter. Returns True if
    the attempt is allowed (count after increment <= limit).

    Uses a dedicated engine connection (committed independently of the
    request's scoped session) — writing through db.session here left
    zero persisted rows in the user gate (AUDIT-R3 fix pass)."""
    bucket = int(time()) // WINDOW
    engine = db.engine
    params = {'ip': key_ip, 'ep': endpoint, 'b': bucket}
    with engine.begin() as conn:
        if engine.dialect.name == 'mysql':
            conn.execute(text(
                "INSERT INTO auth_attempts (ip, endpoint, window_start, count) "
                "VALUES (:ip, :ep, :b, 1) ON DUPLICATE KEY UPDATE count = count + 1"),
                params)
        else:  # SQLite (tests/dev): INSERT OR IGNORE then UPDATE in one txn
            conn.execute(text(
                "INSERT OR IGNORE INTO auth_attempts (ip, endpoint, window_start, count) "
                "VALUES (:ip, :ep, :b, 0)"), params)
            conn.execute(text(
                "UPDATE auth_attempts SET count = count + 1 WHERE ip = :ip "
                "AND endpoint = :ep AND window_start = :b"), params)
        count = conn.execute(text(
            "SELECT count FROM auth_attempts WHERE ip = :ip AND endpoint = :ep "
            "AND window_start = :b"), params).scalar()
    return count is not None and count <= limit


def register_auth_limits(app):
    attempts = OrderedDict()
    lock = Lock()

    @app.before_request
    def limit_auth_requests():
        limit = LIMITS.get(request.endpoint)
        if request.method != 'POST' or limit is None:
            return None
        ip = request.remote_addr or ''
        key = (ip, request.endpoint)
        # In-memory pre-filter (fast path, single process).
        now = monotonic()
        with lock:
            while attempts and next(iter(attempts.values()))[0] + WINDOW <= now:
                attempts.popitem(last=False)
            started, count = attempts.get(key, (now, 0))
            if count >= limit:
                return jsonify(error='Too many authentication requests'), 429, {'Retry-After': str(WINDOW)}
            attempts[key] = (started, count + 1)
            if len(attempts) > 4096:
                attempts.popitem(last=False)
        # DB-authoritative check (shared across workers). The counter
        # commits on its own connection; the request session is untouched.
        try:
            allowed = _db_count_and_increment(ip, request.endpoint, limit)
        except Exception:
            allowed = True  # fail open to the in-memory limiter
        if not allowed:
            return jsonify(error='Too many authentication requests'), 429, {'Retry-After': str(WINDOW)}
        return None
