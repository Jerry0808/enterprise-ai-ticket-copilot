from fastapi import APIRouter, HTTPException, Request, Response

from services.demo_access_service import access_required, basic_authorized, cloud_demo
from services.demo_session_service import COOKIE, TTL_SECONDS, issue_session, revoke_session, trusted_browser_origin

router = APIRouter()


@router.get("/demo/session")
def session_status():
    # Middleware verifies the session on every read, not just during login.
    return {"authenticated": True}


@router.post("/demo/session")
def login(request: Request, response: Response):
    if not access_required() or not basic_authorized(request):
        raise HTTPException(401, "Demo login required")
    revoke_session(request.cookies.get(COOKIE))
    response.set_cookie(COOKIE, issue_session(), max_age=TTL_SECONDS, httponly=True,
                        secure=cloud_demo(), samesite="strict", path="/")
    response.headers["Cache-Control"] = "no-store"
    return {"authenticated": True}


@router.delete("/demo/session")
def logout(request: Request, response: Response):
    # Allows clearing an expired cookie too; never returns application data.
    if not trusted_browser_origin(request):
        raise HTTPException(403, "Trusted demo origin required")
    revoke_session(request.cookies.get(COOKIE))
    response.delete_cookie(COOKIE, path="/", httponly=True, secure=cloud_demo(), samesite="strict")
    response.headers["Cache-Control"] = "no-store"
    return {"authenticated": False}
