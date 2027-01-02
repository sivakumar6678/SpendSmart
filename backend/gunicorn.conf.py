# Phase 7: single-host gunicorn configuration (example — adjust to host).
# Auth throttling is DB-backed (AUDIT-R3) so multiple workers are safe;
# the per-user row lock serializes financial writers on MySQL.
import os

bind = os.environ.get('GUNICORN_BIND', '127.0.0.1:5000')
workers = int(os.environ.get('GUNICORN_WORKERS', '2'))
threads = int(os.environ.get('GUNICORN_THREADS', '2'))
timeout = int(os.environ.get('GUNICORN_TIMEOUT', '120'))
graceful_timeout = 30
keepalive = 5
accesslog = '-'
# Exclude query strings, referrers and cookies from access logs.
access_log_format = '%(t)s %(m)s %(U)s %(s)s %(D)s'
errorlog = '-'
loglevel = os.environ.get('GUNICORN_LOGLEVEL', 'info')
# Behind a reverse proxy, the proxy must set X-Forwarded-For and the app
# must trust it at the WSGI layer (see ENVIRONMENT_SETUP.md runbook) —
# otherwise auth throttling buckets all users by the proxy IP.
proxy_protocol = False
forwarded_allow_ips = os.environ.get('GUNICORN_FORWARDED_IPS', '127.0.0.1')
