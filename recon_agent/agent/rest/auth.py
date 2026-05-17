"""POST /api/auth/login + GET /api/auth/me"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from recon_agent.shared.auth import create_token, verify_password
from recon_agent.shared.orm import User

from .deps import get_current_user, get_session
from .schemas import LoginIn, LoginOut, UserOut

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login", response_model=LoginOut)
async def login(body: LoginIn, s: AsyncSession = Depends(get_session)) -> LoginOut:
    user = (await s.execute(select(User).where(User.id == body.username))).scalars().first()
    if user is None or not user.active or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid credentials")
    token = create_token(user_id=user.id, role=user.role)
    return LoginOut(token=token, user=UserOut(id=user.id, name=user.name, role=user.role))


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user)) -> UserOut:
    return UserOut(id=user.id, name=user.name, role=user.role)
