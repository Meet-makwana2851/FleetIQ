from datetime import datetime, timedelta, timezone
from uuid import uuid4
from fastapi import Response
from starlette.requests import Request
import pytest

from app.main import _issue_tokens, refresh_tokens
from app.models import UserSession
from app.schemas import RefreshIn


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


def test_refresh_token_rotation_and_reuse_detection():
    user = type("U", (), {"id": uuid4(), "is_active": True})()
    db = _FakeQuerySession(user)
    req = Request({"type": "http", "headers": []})
    resp = Response()

    issued = _issue_tokens(db, user.id, resp)
    old_refresh = issued["refresh_token"]
    assert old_refresh
    assert len(db.sessions) == 1

    rotated = refresh_tokens(req, Response(), RefreshIn(refresh_token=old_refresh), db)
    new_refresh = rotated["refresh_token"]
    assert new_refresh != old_refresh
    assert db.sessions[0].revoked_at is not None
    assert db.sessions[1].revoked_at is None

    # Reusing the old rotated token revokes all active sessions for the user
    with pytest.raises(Exception) as exc_info:
        refresh_tokens(req, Response(), RefreshIn(refresh_token=old_refresh), db)
    assert "reuse" in str(exc_info.value).lower()
    assert db.sessions[1].revoked_at is not None
