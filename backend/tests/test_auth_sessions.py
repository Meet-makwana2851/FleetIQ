from http.cookies import SimpleCookie
from uuid import uuid4
from fastapi import Response
from starlette.requests import Request
import pytest

from app.main import _issue_tokens, refresh_tokens
from app.models import UserSession


class _FakeQuerySession:
    def __init__(self, user):
        self.user = user
        self.sessions: list[UserSession] = []

    def add(self, obj):
        self.sessions.append(obj)

    def flush(self):
        pass

    def commit(self):
        pass

    def get(self, _model, _id):
        return self.user

    def scalar(self, stmt):
        params = stmt.compile().params
        target_hash = next(iter(params.values()))
        return next((s for s in self.sessions if s.token_hash == target_hash), None)

    def scalars(self, _stmt):
        return [s for s in self.sessions if s.revoked_at is None]


def _extract_refresh_cookie(resp: Response) -> str:
    set_cookie = resp.headers.get("set-cookie", "")
    cookie = SimpleCookie()
    cookie.load(set_cookie)
    assert "fleetiq_refresh" in cookie
    assert "httponly" in set_cookie.lower()
    return cookie["fleetiq_refresh"].value


def _req_with_cookie(token: str) -> Request:
    return Request({"type": "http", "headers": [(b"cookie", f"fleetiq_refresh={token}".encode())]})


def test_refresh_token_rotation_and_reuse_detection():
    user = type("U", (), {"id": uuid4(), "is_active": True})()
    db = _FakeQuerySession(user)
    resp = Response()

    issued = _issue_tokens(db, user.id, resp)
    assert "refresh_token" not in issued
    old_refresh = _extract_refresh_cookie(resp)
    assert old_refresh
    assert len(db.sessions) == 1

    rot_resp = Response()
    rotated = refresh_tokens(_req_with_cookie(old_refresh), rot_resp, db)
    assert "refresh_token" not in rotated
    new_refresh = _extract_refresh_cookie(rot_resp)
    assert new_refresh != old_refresh
    assert db.sessions[0].revoked_at is not None
    assert db.sessions[1].revoked_at is None

    # Reusing the old rotated token revokes all active sessions for the user
    with pytest.raises(Exception) as exc_info:
        refresh_tokens(_req_with_cookie(old_refresh), Response(), db)
    assert "reuse" in str(exc_info.value).lower()
    assert db.sessions[1].revoked_at is not None
