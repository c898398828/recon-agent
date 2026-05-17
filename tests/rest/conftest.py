"""Shared fixtures: 启动 TestClient + seed alice/bob + 生成 JWT。"""
import asyncio

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from recon_agent.agent.app import app
from recon_agent.shared.auth import create_token, hash_password
from recon_agent.shared.db import SessionLocal, engine
from recon_agent.shared.orm import User


@pytest.fixture(autouse=True)
def _fresh_engine():
    """每个 test 前后强制 dispose,避免跨 portal loop 问题。"""
    async def _dispose():
        try:
            await engine.dispose()
        except Exception:
            pass
    asyncio.run(_dispose())
    yield
    asyncio.run(_dispose())


@pytest.fixture
def seed_users():
    """确保 alice/bob 在 users 表,密码已知。"""
    async def _setup():
        async with SessionLocal() as s:
            for uid, role, pw in [("alice", "accountant", "alice123"),
                                  ("bob",   "supervisor", "bob123")]:
                existing = (await s.execute(select(User).where(User.id == uid))).scalars().first()
                if existing is None:
                    s.add(User(id=uid, name=uid.title(), role=role, password_hash=hash_password(pw)))
                else:
                    existing.password_hash = hash_password(pw)
                    existing.active = True
                    existing.role = role
            await s.commit()
        # Dispose 让 pool 不残留 loop_A 的连接,后续 TestClient portal loop 重新建池
        await engine.dispose()
    asyncio.run(_setup())


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def alice_token():
    return create_token(user_id="alice", role="accountant")


@pytest.fixture
def bob_token():
    return create_token(user_id="bob", role="supervisor")
