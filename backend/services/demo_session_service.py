"""Bounded, process-local demo sessions. Restart requires login; no stored passwords."""
import hashlib
import hmac
import os
import secrets
from threading import Lock
from time import monotonic

COOKIE = "copilot_demo_session"
TTL_SECONDS = 8 * 60 * 60
_sessions: dict[str, tuple[float, str]] = {}
_lock = Lock()


def credential_scope():
    return hashlib.sha256((os.getenv("DEMO_ACCESS_USERNAME", "") + "\0" + os.getenv("DEMO_ACCESS_PASSWORD", "")).encode()).hexdigest()


def issue_session():
    token = secrets.token_urlsafe(32)
    with _lock:
        now = monotonic()
        for expired in [key for key, (until, _) in _sessions.items() if until <= now]:
            del _sessions[expired]
        if len(_sessions) >= 128:
            del _sessions[next(iter(_sessions))]
        _sessions[token] = (now + TTL_SECONDS, credential_scope())
    return token


def valid_session(token):
    if not token:
        return False
    with _lock:
        record = _sessions.get(token)
        if not record:
            return False
        until, scope = record
        if until <= monotonic() or not hmac.compare_digest(scope, credential_scope()):
            del _sessions[token]
            return False
        return True


def revoke_session(token):
    with _lock:
        _sessions.pop(token, None)


def trusted_browser_origin(request):
    configured = os.getenv("CORS_ORIGINS", "")
    origins = {value.strip() for value in configured.split(",") if value.strip()} or {
        "http://127.0.0.1:5173", "http://localhost:5173"}
    return request.headers.get("origin") in origins
