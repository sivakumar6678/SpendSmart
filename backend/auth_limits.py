from collections import OrderedDict
from threading import Lock
from time import monotonic

from flask import jsonify, request


def register_auth_limits(app):
    limits = {'api.login': 20, 'api.signup': 10, 'api.reset_password': 10, 'api.request_password_recovery': 5}
    attempts = OrderedDict()
    lock = Lock()
    window = 60

    @app.before_request
    def limit_auth_requests():
        limit = limits.get(request.endpoint)
        if request.method != 'POST' or limit is None:
            return None
        key = (request.remote_addr, request.endpoint)
        now = monotonic()
        with lock:
            while attempts and next(iter(attempts.values()))[0] + window <= now:
                attempts.popitem(last=False)
            if key not in attempts and len(attempts) >= 4096:
                return jsonify(error='Too many authentication requests'), 429, {'Retry-After': str(window)}
            started, count = attempts.get(key, (now, 0))
            if count >= limit:
                return jsonify(error='Too many authentication requests'), 429, {'Retry-After': str(window)}
            attempts[key] = (started, count + 1)
        return None
