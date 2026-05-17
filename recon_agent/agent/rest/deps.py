"""FastAPI shared dependencies for REST routes."""
from typing import AsyncIterator

from fastapi import Depends, Header, HTTPException, status
from jose import JWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from recon_agent.shared.auth import decode_token
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import User


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as s:
        yield s


async def get_current_user(
    authorization: str | None = Header(default=None),
    s: AsyncSession = Depends(get_session),
) -> User:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing bearer token")
    token = authorization.removeprefix("Bearer ").strip()
    try:
        payload = decode_token(token)
    except JWTError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, f"invalid token: {e}")
    user_id = payload.get("sub")
    user = (await s.execute(select(User).where(User.id == user_id))).scalars().first()
    if user is None or not user.active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "user not found / inactive")
    return user


async def require_supervisor(user: User = Depends(get_current_user)) -> User:
    if user.role != "supervisor":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "supervisor role required")
    return user


async def require_accountant(user: User = Depends(get_current_user)) -> User:
    if user.role != "accountant":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "accountant role required")
    return user
