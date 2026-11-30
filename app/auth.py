"""Session credentials. A session is addressed by an unguessable UUID4 token.

The token must be presented on every session-scoped route, either as
`Authorization: Bearer <token>` (the page keeps it in sessionStorage) or as the
HttpOnly SameSite=Strict `exam_token` cookie set by /exam/start. A URL that
contains the token is not enough on its own: without credentials the route is
refused. Wrong token for the URL -> 403; no/unknown token -> 401.
"""
import hmac
import uuid

from fastapi import HTTPException, Request
from sqlmodel import select

COOKIE = "exam_token"


def new_token():
    return str(uuid.uuid4())


def _valid(t):
    try:
        return str(uuid.UUID(t)) == t.lower() and uuid.UUID(t).version == 4
    except (ValueError, AttributeError, TypeError):
        return False


def token_of(request: Request):
    h = request.headers.get("authorization", "")
    if h[:7].lower() == "bearer ":
        return h[7:].strip()
    return request.cookies.get(COOKIE)


def session_for(db, request: Request, path_token=None):
    """Return the ExamSession these credentials belong to, or raise 401/403."""
    from app.capture import ExamSession  # late: capture imports nothing from here
    t = token_of(request)
    if not t or not _valid(t):
        raise HTTPException(401, "Session token required.")
    s = db.exec(select(ExamSession).where(ExamSession.token == t.lower())).first()
    if s is None:
        raise HTTPException(401, "Invalid session token.")
    if path_token is not None and not hmac.compare_digest(str(path_token).lower(), s.token):
        raise HTTPException(403, "This token does not belong to that session.")
    return s
