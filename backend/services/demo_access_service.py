"""Shared demo gate, not RBAC. Opt-in cloud mode fails closed at startup."""
import base64
import binascii
import hmac
import os
import ipaddress
from urllib.parse import urlsplit
from sqlalchemy.engine import make_url

from starlette.responses import JSONResponse


def cloud_demo():
    return os.getenv("APP_ENV", "local") == "cloud_demo"


def demo_email():
    return os.getenv("EMAIL_MODE", "live") == "demo"


def access_required():
    return cloud_demo() or os.getenv("DEMO_ACCESS_ENABLED", "false").lower() == "true"


def local_no_auth():
    return os.getenv("LOCAL_DEMO_NO_AUTH", "false").lower() == "true"


def valid_local_demo_settings():
    return (os.getenv("APP_ENV", "local") == "local" and demo_email()
            and not access_required()
            and os.getenv("QUALITY_EVALUATION_ENABLED", "false").lower() == "false")


def loopback_request(request):
    # Do not trust proxy headers in this deliberately local-only mode.
    try:
        return (request.client is not None and ipaddress.ip_address(request.client.host).is_loopback
                and request.url.hostname in {"127.0.0.1", "localhost", "::1"}
                and not any(name in request.headers for name in
                            ("forwarded", "x-forwarded-for", "x-forwarded-host")))
    except ValueError:
        return False


def validate_cloud_settings():
    if local_no_auth() and not valid_local_demo_settings():
        raise RuntimeError("Local no-auth requires local environment, demo email, quality off and protected access off")
    if access_required() and (not os.getenv("DEMO_ACCESS_USERNAME") or len(os.getenv("DEMO_ACCESS_PASSWORD", "")) < 16):
        raise RuntimeError("Demo access requires a username and password of at least 16 characters")
    if not cloud_demo():
        return
    if not os.getenv("DEMO_ACCESS_USERNAME") or len(os.getenv("DEMO_ACCESS_PASSWORD", "")) < 16:
        raise RuntimeError("Cloud demo requires a shared access credential of at least 16 characters")
    if not demo_email() or os.getenv("RAG_MODE") != "document":
        raise RuntimeError("Cloud demo requires document RAG and demo-only email")
    if not os.getenv("CORS_ORIGINS") or "*" in os.getenv("CORS_ORIGINS", ""):
        raise RuntimeError("Cloud demo requires explicit HTTPS CORS origins")
    if any(not origin.strip().startswith("https://") for origin in os.environ["CORS_ORIGINS"].split(",")):
        raise RuntimeError("Cloud demo requires HTTPS CORS origins")
    try:
        database_url = make_url(os.getenv("DATABASE_URL", ""))
        valid_database = database_url.get_backend_name() == "postgresql" and database_url.query.get("sslmode") in {"require", "verify-ca", "verify-full"}
        valid_origins = all(urlsplit(origin.strip()).netloc and not urlsplit(origin.strip()).path
                            for origin in os.environ["CORS_ORIGINS"].split(","))
    except Exception:
        valid_database = valid_origins = False
    if not valid_database or not valid_origins:
        raise RuntimeError("Cloud database requires PostgreSQL TLS; CORS requires origin URLs without paths")
    for name in ("AI_GENERATION_DAILY_LIMIT", "AI_EVALUATION_DAILY_LIMIT"):
        try:
            valid_limit = 0 <= int(os.getenv(name, "10")) <= 100
        except ValueError:
            valid_limit = False
        if not valid_limit:
            raise RuntimeError("Demo daily AI limits must be integers between 0 and 100")


def basic_authorized(request):
    authorized = False
    try:
        scheme, encoded = request.headers.get("authorization", "").split(" ", 1)
        if scheme.lower() == "basic":
            user, password = base64.b64decode(encoded, validate=True).decode("utf-8").split(":", 1)
            authorized = bool(os.getenv("DEMO_ACCESS_PASSWORD")) and hmac.compare_digest(
                user.encode(), os.getenv("DEMO_ACCESS_USERNAME", "").encode()) and hmac.compare_digest(
                password.encode(), os.getenv("DEMO_ACCESS_PASSWORD", "").encode())
    except (ValueError, UnicodeError, binascii.Error):
        pass
    return authorized


async def require_demo_access(request, call_next):
    if (os.getenv('QUALITY_EVAL_DEMO_CONTROLLED_INTAKE', '').lower() == 'true'
            and request.method == 'POST' and request.url.path.endswith('/ai-workflow')):
        return JSONResponse({'detail': 'Controlled rehearsal uses one server-owned generation; retries disabled'}, status_code=403)
    if local_no_auth():
        if not valid_local_demo_settings() or not loopback_request(request):
            return JSONResponse({"detail": "Local demo requires a direct loopback connection"}, status_code=403)
        origin = request.headers.get("origin")
        allowed_origins = {"http://127.0.0.1:5173", "http://localhost:5173", str(request.base_url).rstrip("/")}
        for configured in os.getenv("CORS_ORIGINS", "").split(","):
            parsed = urlsplit(configured.strip())
            if parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost", "::1"} and not parsed.path:
                allowed_origins.add(configured.strip())
        if origin is not None and origin not in allowed_origins:
            return JSONResponse({"detail": "Local demo origin required"}, status_code=403)
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            import re
            if origin is None:
                return JSONResponse({"detail": "Local demo origin required"}, status_code=403)
            allowed = request.method == "POST" and (request.url.path in {"/tickets", "/support/tickets"}
                or re.fullmatch(r"/tickets/\d+/(ai-workflow|demo-send)", request.url.path)
                or re.fullmatch(r"/tickets/\d+/drafts/[0-9a-fA-F-]+/(quality-check|proofread)", request.url.path))
            if (os.getenv("ENABLE_QUALITY_EVAL_DEMO", "").lower() == "true"
                    and request.method == "POST" and (request.url.path == "/quality-demo/evaluate"
                    or re.fullmatch(r"/quality-demo/runs/[0-9a-f-]{36}/optimize", request.url.path))):
                allowed = True
            if not allowed:
                return JSONResponse({"detail": "Action disabled in local demo"}, status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response
    if not access_required():
        return await call_next(request)
    if request.url.path == "/health" or request.method == "OPTIONS":
        return await call_next(request)
    if (request.method == "POST" and request.url.path == "/support/tickets") or (
            request.method == "DELETE" and request.url.path == "/demo/session"):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response
    from services.demo_session_service import COOKIE, valid_session, trusted_browser_origin
    basic = basic_authorized(request)
    cookie = valid_session(request.cookies.get(COOKIE))
    authorized = basic or cookie
    if not authorized:
        # This is an application login, not browser HTTP authentication. A Basic
        # challenge can make Chrome cache/replay credentials after cookie logout
        # or block reload behind its native authentication dialog.
        return JSONResponse({"detail": "Demo access required"}, status_code=401,
                            headers={"Cache-Control": "no-store"})
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        # Cookies are browser-ambient credentials. Protect writes from another
        # local web origin as well as cross-site requests; CORS alone is not CSRF.
        if not basic and not trusted_browser_origin(request):
            return JSONResponse({"detail": "Trusted demo origin required"}, status_code=403)
        import re
        allowed = request.method == "POST" and (request.url.path in {"/tickets", "/demo/session"} or
            re.fullmatch(r"/tickets/\d+/(ai-workflow|demo-send)", request.url.path) or
            re.fullmatch(r"/tickets/\d+/drafts/[0-9a-fA-F-]+/(quality-check|proofread)", request.url.path) or
            re.fullmatch(r"/quality/evaluations/[0-9a-fA-F-]+/retry", request.url.path))
        if (os.getenv("ENABLE_QUALITY_EVAL_DEMO", "").lower() == "true"
                and request.method == "POST" and (request.url.path == "/quality-demo/evaluate"
                or re.fullmatch(r"/quality-demo/runs/[0-9a-f-]{36}/optimize", request.url.path))):
            allowed = True
        if not allowed:
            return JSONResponse({"detail": "Action disabled in protected demo"}, status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response
