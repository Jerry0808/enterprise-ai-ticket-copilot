# Security Audit v1（基本資安稽核）

## Scope / claim boundary

Current-checkout static review plus isolated SQLite API tests and React server
rendering tests. This is not penetration testing, OWASP certification or a claim
of production/enterprise security. No live AI, Gmail or production DB operations.

## SQL injection

API filtering, primary-key lookup and knowledge linking use SQLModel/SQLAlchemy
bound expressions. No request-controlled raw SQL was found.
The raw SQL inventory is `check_db.py:con.execute` (fixed SELECT of KB metadata)
and `check_ticket_knowledge.py:con.execute` (fixed SELECT of links). Both are local
diagnostic scripts with no API input; no change needed.
Regression sends three SQL payloads through POST /tickets and the actual
GET /knowledge?category filter: strings persist literally, no broad matches,
and both tables remain readable. This does not prove authorization: GET /tickets
is intentionally unprotected and returns all Tickets.

## XSS

Customer, AI and knowledge fields are React text/textarea content. No unsafe
HTML sink or untrusted dynamic href/src was found in src. The static skip-link
anchor is not data-controlled. Policy emphasis still renders escaped text.
All three requested script/image/javascript-link payloads are checked in open
and resolved workspaces. These are deterministic rendering tests, not a live
browser execution test. No sanitizer dependency was introduced.

## Secrets

Current .env files are ignored and no .env is tracked. Examples contain empty
provider credentials and a placeholder database password. Frontend reads only
the public VITE_API_BASE_URL. Operational logging tests use synthetic secret
sentinels and verify exception text/credentials are not logged.
Static secret inspection is limited to current files; it does not certify Git
history, external log stores, deployed build artifacts or third-party loggers.
Do not enable provider/HTTP debug logging. Local diagnostic scripts print data;
they must not be used against real customer data or published as logs.

## CORS

CORS_ORIGINS accepts explicit comma-separated origins; local defaults are
localhost/127.0.0.1:5173. Wildcard * is rejected. Credentials remain enabled,
methods/headers allow *. Tests cover explicit allowed and denied origin
preflights. CORS is not authentication and does not restrict non-browser callers.

## Input validation / fixes

FIXED: blank subject/description previously passed TicketCreate. A validator now
rejects empty/whitespace-only values with 422 without trimming valid content.
FIXED: TicketKnowledgeLinkRequest previously ignored unknown fields; it now
forbids extras with 422. No schema or successful response changes.

New tests cover malformed IDs (422), negative/nonexistent IDs (404), invalid
inbox limits (422) before providers, and literal SQL payloads. Existing tests
cover missing fields, invalid channels, server-owned extras, blank final response,
resolved conflicts, repeated send prevention and uncertain SMTP/DB outcomes.
No general email-format validation or request-size/list-count limits are claimed.
Unexpected provider exceptions in individual AI endpoints can still produce a
generic 500; full framework/provider traceback sanitization is not verified.

## Evidence

`tests/test_security_audit.py`, existing CORS/creation/resolve/outbound/logging/PII
tests, and `tests/frontend/presentation.test.mjs`. Run backend discovery only
under tests: legacy `test_gemini.py` performs a live call when imported and is
not part of the isolated unittest suite.

## Remaining risks / explicit non-goals

Authentication, RBAC, rate limiting, full audit trail and production security
hardening are NOT IMPLEMENTED. Do not publicly expose this unrestricted MVP:
API callers can read customer data and invoke AI/inbox/send operations.
SMTP and DB commits are not atomic; do not blindly resend uncertain submissions.
PII detection and prompt rules do not guarantee complete privacy or groundedness.
Dependency vulnerability scanning, Git-history secret scanning, browser-level
penetration testing and exhaustive concurrent abuse testing were NOT TESTED.
JWT/OAuth/WAF/CSP/CSRF frameworks and new infrastructure are out of scope.
