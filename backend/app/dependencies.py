from dataclasses import dataclass
from uuid import UUID
import jwt
from fastapi import Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db import get_db, set_tenant_context, set_user_context
from app.models import Membership, User
from app.security import decode_access_token

bearer = HTTPBearer(auto_error=False)


@dataclass
class Actor:
    user: User
    tenant_id: UUID
    role: str


def current_actor(credentials: HTTPAuthorizationCredentials | None = Depends(bearer), x_tenant_id: UUID = Header(alias="X-Tenant-ID"), db: Session = Depends(get_db)) -> Actor:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Bearer token required")
    try:
        payload = decode_access_token(credentials.credentials)
        user_id = UUID(payload["sub"])
    except (jwt.PyJWTError, ValueError, KeyError):
        raise HTTPException(status_code=401, detail="Invalid or expired access token") from None
    user = db.get(User, user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="Account is unavailable")
    set_user_context(db, str(user.id))
    set_tenant_context(db, str(x_tenant_id))
    membership = db.scalar(select(Membership).where(Membership.tenant_id == x_tenant_id, Membership.user_id == user_id))
    if not membership:
        raise HTTPException(status_code=403, detail="You are not a member of this company")
    return Actor(user=user, tenant_id=x_tenant_id, role=membership.role)


def require_roles(*roles: str):
    def check(actor: Actor = Depends(current_actor)) -> Actor:
        if actor.role not in roles:
            raise HTTPException(status_code=403, detail="Insufficient company permissions")
        return actor
    return check
