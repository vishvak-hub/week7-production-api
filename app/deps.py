import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordBearer
from pydantic import BaseModel

from app.db import SessionLocal, set_tenant
from app.security import decode_token

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/login")  # missing token -> 401


class CurrentUser(BaseModel):
    id: int
    tenant_id: int
    role: str
    username: str


async def get_current_user(request: Request, token: str = Depends(oauth2_scheme)) -> CurrentUser:
    try:
        p = decode_token(token)
        user = CurrentUser(id=int(p["sub"]), tenant_id=int(p["tenant_id"]),
                           role=p["role"], username=p.get("username", ""))
    except (jwt.PyJWTError, KeyError, ValueError):   # expired / tampered / malformed
        raise HTTPException(401, "Invalid or expired token",
                            headers={"WWW-Authenticate": "Bearer"})
    request.state.user_id = user.id          # picked up by the logging middleware
    request.state.tenant_id = user.tenant_id
    return user


def require_role(*roles: str):
    async def checker(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role not in roles:
            raise HTTPException(403, "Insufficient role")
        return user
    return checker


async def get_tenant_db(user: CurrentUser = Depends(get_current_user)):
    """One transaction per request, with the tenant set for Row Level Security."""
    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, user.tenant_id)
            yield session
