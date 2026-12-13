from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.models.orm import User
from app.services.auth import verify_token
from app.services.context import AppContext

bearer = HTTPBearer(auto_error=False)


def get_ctx(request: Request) -> AppContext:
    return request.app.state.ctx


def get_db(ctx: AppContext = Depends(get_ctx)):
    db = ctx.SessionLocal()
    try:
        yield db
    finally:
        db.close()


def current_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer), ctx: AppContext = Depends(get_ctx),
                 db=Depends(get_db)) -> User:
    uid = verify_token(creds.credentials, ctx.settings) if creds else None
    user = db.get(User, uid) if uid else None
    if not user:
        raise HTTPException(401, "Not authenticated", headers={"WWW-Authenticate": "Bearer"})
    return user
