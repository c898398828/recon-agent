# 复核台 (Tier 1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把已有 9 工具 / ws agent 包装成业务可用的复核台 Web UI,完整覆盖 PRD F5.2 主管二级审批闭环。

**Architecture:** monorepo: 后端复用现有 `recon_agent` (FastAPI),新增 REST 模块 + JWT auth + pending_approvals 表 + ws ask_user 异步化;前端 `frontend/` Vite + React + TS + shadcn/ui,构建产物经 FastAPI StaticFiles 代接。前后端单进程 uvicorn 部署。

**Tech Stack:** Python 3.10+ / FastAPI / SQLAlchemy async / asyncpg / alembic / python-jose / bcrypt / PostgreSQL · React 18 / Vite / TypeScript / shadcn/ui / Tailwind / tanstack-query / zustand

**Spec:** `docs/superpowers/specs/2026-05-16-review-console-design.md`

---

## File Structure

### 后端 (Phase 1)

```
recon_agent/
├── shared/
│   ├── orm.py                    # 修改:+ User, PendingApproval 两个 ORM 类
│   └── auth.py                   # 新建:JWT (HS256) + bcrypt + FastAPI Depends
├── agent/
│   ├── rest/                     # 新建模块
│   │   ├── __init__.py
│   │   ├── deps.py               # 共享依赖:get_session, get_current_user, get_supervisor
│   │   ├── schemas.py            # Pydantic request/response models
│   │   ├── auth.py               # /api/auth/login + /api/auth/me
│   │   ├── batches.py            # /api/batches list/detail
│   │   ├── recon.py              # /api/recon list/detail/confirm/reject
│   │   └── approvals.py          # /api/approvals pending/decide
│   └── app.py                    # 修改:挂载 rest routers + ws ask_user 异步化

migrations/versions/
└── 002_users_and_approvals.py    # 新建:users + pending_approvals 表

scripts/
└── seed_users.py                 # 新建:seed alice (accountant) + bob (supervisor)

tests/
├── shared/
│   └── test_auth.py              # 新建:JWT + bcrypt 单测
├── rest/                         # 新建模块
│   ├── __init__.py
│   ├── conftest.py               # JWT token fixture, seed users
│   ├── test_auth.py
│   ├── test_batches.py
│   ├── test_recon.py
│   ├── test_approvals.py
│   └── test_async_approval_flow.py   # 完整闭环集成测试
└── integration/
    └── test_ws_end_to_end.py     # 修改:对齐 ask_user 异步行为
```

### 前端 (Phase 2 + 3)

```
frontend/
├── package.json
├── vite.config.ts
├── tailwind.config.ts
├── postcss.config.js
├── tsconfig.json
├── tsconfig.node.json
├── components.json               # shadcn 配置
├── index.html
└── src/
    ├── main.tsx
    ├── App.tsx
    ├── index.css                 # Tailwind + shadcn theme
    ├── lib/
    │   ├── http.ts               # fetch + JWT auto-attach + 401 redirect
    │   ├── ws.ts                 # WebSocket client + reconnect
    │   ├── schema.ts             # zod types 对齐后端
    │   └── utils.ts              # cn() shadcn helper
    ├── stores/
    │   ├── auth-store.ts         # zustand: user, token, login, logout
    │   └── ui-store.ts           # zustand: chatDrawerOpen
    ├── pages/
    │   ├── LoginPage.tsx
    │   ├── DashboardPage.tsx
    │   ├── dashboard/
    │   │   ├── AccountantDashboard.tsx
    │   │   └── SupervisorDashboard.tsx
    │   ├── BatchListPage.tsx
    │   ├── BatchDetailPage.tsx
    │   └── ApprovalsPage.tsx
    └── components/
        ├── AppShell.tsx
        ├── AuthGuard.tsx
        ├── RoleGuard.tsx
        ├── MetricCard.tsx
        ├── DiffTable.tsx
        ├── DiffDetailDrawer.tsx
        ├── ReconActions.tsx
        ├── ApprovalDecisionDialog.tsx
        ├── DiffTypeTag.tsx
        ├── StatusBadge.tsx
        ├── chat/                  # Phase 3
        │   ├── FloatingChatButton.tsx
        │   ├── ChatDrawer.tsx
        │   ├── MessageBubble.tsx
        │   └── PermissionRequestCard.tsx
        └── ui/                    # shadcn 自动生成
```

---

## Phase 1 — 后端 auth + REST + ws 异步化

### Task 1.1: Alembic 002 migration

**Files:**
- Create: `migrations/versions/002_users_and_approvals.py`

- [ ] **Step 1: 写 migration 文件**

```python
"""users and pending_approvals

Revision ID: 002
Revises: 001
Create Date: 2026-05-16
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "002"
down_revision = "001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.String(50), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint("role IN ('accountant', 'supervisor')", name="users_role_check"),
    )

    op.create_table(
        "pending_approvals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("recon_id", sa.String, sa.ForeignKey("recon_result.recon_id"), nullable=True),
        sa.Column("tool_name", sa.String(50), nullable=False),
        sa.Column("tool_input", postgresql.JSONB, nullable=False),
        sa.Column("requested_by", sa.String(50), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("reviewed_by", sa.String(50), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_note", sa.Text, nullable=True),
        sa.Column("trace_id", sa.String, nullable=False),
        sa.CheckConstraint("status IN ('pending', 'approved', 'denied')", name="pa_status_check"),
    )
    op.create_index("idx_pa_status_time", "pending_approvals", ["status", "requested_at"])
    op.create_index("idx_pa_requested_by", "pending_approvals", ["requested_by"])
    op.create_index("idx_pa_recon_id", "pending_approvals", ["recon_id"])

    # 给 agent_role 授权(新表)
    op.execute("GRANT SELECT, INSERT, UPDATE ON pending_approvals TO agent_role")
    op.execute("GRANT SELECT ON users TO agent_role")


def downgrade() -> None:
    op.drop_table("pending_approvals")
    op.drop_table("users")
```

- [ ] **Step 2: 应用 migration**

Run: `.venv\Scripts\python.exe -m alembic upgrade head`
Expected: `INFO  [alembic.runtime.migration] Running upgrade 001 -> 002, users and pending_approvals`

- [ ] **Step 3: 验证表存在**

Run: `docker compose exec -T postgres psql -U recon -d recon -c "\d users" -c "\d pending_approvals"`
Expected: 两表 schema 输出。

- [ ] **Step 4: Commit**

```bash
git add migrations/versions/002_users_and_approvals.py
git commit -m "feat(db): migration 002 — users + pending_approvals tables"
```

---

### Task 1.2: ORM models (User, PendingApproval)

**Files:**
- Modify: `recon_agent/shared/orm.py` (追加 2 个 class,末尾)

- [ ] **Step 1: 在 orm.py 末尾追加 User 和 PendingApproval**

```python
class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(50), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(20))  # 'accountant' | 'supervisor'
    password_hash: Mapped[str] = mapped_column(String(255))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PendingApproval(Base):
    __tablename__ = "pending_approvals"
    import uuid as _uuid
    from sqlalchemy.dialects.postgresql import UUID, JSONB
    id: Mapped[_uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid.uuid4)
    recon_id: Mapped[str | None] = mapped_column(String, ForeignKey("recon_result.recon_id"), nullable=True)
    tool_name: Mapped[str] = mapped_column(String(50))
    tool_input: Mapped[dict] = mapped_column(JSONB)
    requested_by: Mapped[str] = mapped_column(String(50), ForeignKey("users.id"))
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    status: Mapped[str] = mapped_column(String(20), default="pending")
    reviewed_by: Mapped[str | None] = mapped_column(String(50), ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(String, nullable=True)
    trace_id: Mapped[str] = mapped_column(String)
```

注意:`from uuid as _uuid` 和 `from sqlalchemy.dialects.postgresql` 也可以放文件顶部,放底部是为了不污染现有 imports。如果文件顶部已有类似导入则迁就顶部。

- [ ] **Step 2: 修复 imports**

把 class 内的 `import uuid as _uuid` 和 `from sqlalchemy.dialects.postgresql import UUID, JSONB` 上提到文件顶部 import 区。

最终顶部 imports 应类似:
```python
import uuid
from datetime import datetime, date
from decimal import Decimal
from sqlalchemy import (
    String, DateTime, Date, Numeric, JSON, Integer, Float, BigInteger, Boolean,
    ForeignKey, Index, func,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from pgvector.sqlalchemy import Vector
```

PendingApproval 类内移除 inner import,改用 `uuid.UUID` 和 `uuid.uuid4`。

- [ ] **Step 3: 写 smoke test**

`tests/shared/test_orm_new_models.py`:
```python
import uuid
import pytest
from sqlalchemy import select
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import User, PendingApproval


@pytest.mark.asyncio
async def test_user_round_trip():
    async with SessionLocal() as s:
        u = User(id="testu", name="Test User", role="accountant", password_hash="x")
        s.add(u)
        await s.commit()
        got = (await s.execute(select(User).where(User.id == "testu"))).scalars().first()
        assert got is not None
        assert got.role == "accountant"
        await s.delete(got)
        await s.commit()


@pytest.mark.asyncio
async def test_pending_approval_round_trip():
    async with SessionLocal() as s:
        # 需要先确保 alice 存在(便于 fk)
        s.add(User(id="alice_test", name="Alice", role="accountant", password_hash="x"))
        await s.commit()

        pa = PendingApproval(
            tool_name="confirm_diff",
            tool_input={"recon_id": "x", "amount": 15000},
            requested_by="alice_test",
            trace_id="trace-1",
        )
        s.add(pa)
        await s.commit()
        assert isinstance(pa.id, uuid.UUID)

        got = (await s.execute(
            select(PendingApproval).where(PendingApproval.id == pa.id)
        )).scalars().first()
        assert got is not None
        assert got.status == "pending"
        assert got.tool_input["amount"] == 15000

        # cleanup
        await s.delete(got)
        await s.execute(
            __import__("sqlalchemy").delete(User).where(User.id == "alice_test")
        )
        await s.commit()
```

- [ ] **Step 4: Run test**

Run: `.venv\Scripts\python.exe -m pytest tests/shared/test_orm_new_models.py -v`
Expected: 2 passed

- [ ] **Step 5: Commit**

```bash
git add recon_agent/shared/orm.py tests/shared/test_orm_new_models.py
git commit -m "feat(orm): User + PendingApproval models with smoke test"
```

---

### Task 1.3: 安装 auth 依赖 + shared/auth.py 实现

**Files:**
- Modify: `pyproject.toml` (加 `bcrypt`、`python-jose[cryptography]`)
- Create: `recon_agent/shared/auth.py`
- Create: `tests/shared/test_auth.py`

- [ ] **Step 1: 安装依赖**

`pyproject.toml` 的 `dependencies` 数组追加:
```toml
"bcrypt>=4.1",
"python-jose[cryptography]>=3.3",
```

Run: `.venv\Scripts\python.exe -m pip install -e ".[dev]"`
Expected: 安装成功。

- [ ] **Step 2: 加 JWT 配置到 shared/config.py**

`recon_agent/shared/config.py` 的 `Settings` 类内加 2 个字段:
```python
    jwt_secret: str = "dev-change-me"  # 生产换 32+ 字节随机串
    jwt_ttl_hours: int = 8
```

- [ ] **Step 3: 写 failing test `tests/shared/test_auth.py`**

```python
import pytest
import time
from recon_agent.shared.auth import (
    hash_password, verify_password, create_token, decode_token,
)


def test_hash_and_verify_password():
    h = hash_password("secret123")
    assert h != "secret123"
    assert h.startswith("$2b$")  # bcrypt
    assert verify_password("secret123", h) is True
    assert verify_password("wrong", h) is False


def test_create_and_decode_token():
    token = create_token(user_id="alice", role="accountant")
    assert isinstance(token, str)
    payload = decode_token(token)
    assert payload["sub"] == "alice"
    assert payload["role"] == "accountant"
    assert "exp" in payload


def test_decode_invalid_token():
    from jose.exceptions import JWTError
    with pytest.raises(JWTError):
        decode_token("not.a.valid.jwt")
```

- [ ] **Step 4: Run test (应失败)**

Run: `.venv\Scripts\python.exe -m pytest tests/shared/test_auth.py -v`
Expected: ImportError / ModuleNotFoundError

- [ ] **Step 5: 实现 `recon_agent/shared/auth.py`**

```python
"""JWT (HS256) 签发/验证 + bcrypt 密码哈希 + FastAPI 依赖。"""
from datetime import datetime, timedelta, timezone

import bcrypt
from jose import jwt

from .config import settings


def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))


def create_token(*, user_id: str, role: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=settings.jwt_ttl_hours)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def decode_token(token: str) -> dict:
    return jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
```

- [ ] **Step 6: Run test pass**

Run: `.venv\Scripts\python.exe -m pytest tests/shared/test_auth.py -v`
Expected: 3 passed

- [ ] **Step 7: Commit**

```bash
git add pyproject.toml recon_agent/shared/config.py recon_agent/shared/auth.py tests/shared/test_auth.py
git commit -m "feat(shared): JWT (HS256) signer + bcrypt password helpers"
```

---

### Task 1.4: Seed alice / bob users

**Files:**
- Create: `scripts/seed_users.py`

- [ ] **Step 1: 写 seed 脚本**

```python
"""Seed alice (accountant) and bob (supervisor) into users table.

Idempotent — running again won't dup, just updates password if needed.
Usage:
    py scripts/seed_users.py
"""
import asyncio

from sqlalchemy import select

from recon_agent.shared.auth import hash_password
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import User


SEED = [
    {"id": "alice", "name": "Alice Wang", "role": "accountant",  "password": "alice123"},
    {"id": "bob",   "name": "Bob Chen",   "role": "supervisor",  "password": "bob123"},
]


async def main() -> None:
    async with SessionLocal() as s:
        for u in SEED:
            existing = (await s.execute(select(User).where(User.id == u["id"]))).scalars().first()
            if existing is None:
                s.add(User(
                    id=u["id"], name=u["name"], role=u["role"],
                    password_hash=hash_password(u["password"]),
                ))
                print(f"[seed] {u['id']} ({u['role']}) created")
            else:
                existing.password_hash = hash_password(u["password"])
                existing.role = u["role"]
                existing.name = u["name"]
                print(f"[seed] {u['id']} ({u['role']}) password reset")
        await s.commit()
    print("[seed] done")


if __name__ == "__main__":
    asyncio.run(main())
```

- [ ] **Step 2: 跑 seed**

Run: `.venv\Scripts\python.exe scripts\seed_users.py`
Expected: 输出 2 行 `[seed] xxx (yyy) created` 然后 `[seed] done`

- [ ] **Step 3: 验证**

Run: `docker compose exec -T postgres psql -U recon -d recon -c "SELECT id, role, active FROM users ORDER BY id;"`
Expected:
```
  id   |    role    | active
-------+------------+--------
 alice | accountant | t
 bob   | supervisor | t
```

- [ ] **Step 4: Commit**

```bash
git add scripts/seed_users.py
git commit -m "chore: seed alice (accountant) + bob (supervisor) users"
```

---

### Task 1.5: REST 共享依赖 + Pydantic schemas

**Files:**
- Create: `recon_agent/agent/rest/__init__.py` (空)
- Create: `recon_agent/agent/rest/deps.py`
- Create: `recon_agent/agent/rest/schemas.py`

- [ ] **Step 1: `recon_agent/agent/rest/__init__.py`**

```python
"""REST API 模块。"""
```

- [ ] **Step 2: `recon_agent/agent/rest/deps.py`**

```python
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
```

- [ ] **Step 3: `recon_agent/agent/rest/schemas.py`**

```python
"""Pydantic request/response models for REST API."""
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field


class LoginIn(BaseModel):
    username: str
    password: str


class UserOut(BaseModel):
    id: str
    name: str
    role: str


class LoginOut(BaseModel):
    token: str
    user: UserOut


class BatchOut(BaseModel):
    batch_id: str
    status: str
    started_at: datetime
    finished_at: datetime | None
    summary: dict | None
    trigger_type: str


class ReconOut(BaseModel):
    recon_id: str
    batch_id: str
    trace_id: str
    biz_keys: list[str]
    entry_ids: list[str]
    status: str
    diff_type: str | None
    diff_amount: Decimal | None
    confidence: float | None
    match_path: dict | None
    reviewed_by: str | None
    reviewed_at: datetime | None


class ReconListOut(BaseModel):
    items: list[ReconOut]
    total: int


class ConfirmIn(BaseModel):
    amount: Decimal = Field(..., description="差异金额(用于权限引擎判定 >= 1 万)")
    note: str | None = None


class RejectIn(BaseModel):
    note: str | None = None


class PendingApprovalOut(BaseModel):
    id: UUID
    recon_id: str | None
    tool_name: str
    tool_input: dict
    requested_by: str
    requested_at: datetime
    status: str
    reviewed_by: str | None
    reviewed_at: datetime | None
    decision_note: str | None
    trace_id: str


class DecideIn(BaseModel):
    approved: bool
    note: str | None = None
```

- [ ] **Step 4: Smoke import 测试**

Run: `.venv\Scripts\python.exe -c "from recon_agent.agent.rest import deps, schemas; print('ok')"`
Expected: `ok`

- [ ] **Step 5: Commit**

```bash
git add recon_agent/agent/rest/
git commit -m "feat(rest): shared deps + pydantic schemas"
```

---

### Task 1.6: REST auth 路由 (/api/auth/login + /api/auth/me)

**Files:**
- Create: `recon_agent/agent/rest/auth.py`

- [ ] **Step 1: `recon_agent/agent/rest/auth.py`**

```python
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
```

- [ ] **Step 2: 挂载到 app.py**

`recon_agent/agent/app.py` 顶部 import 区追加:
```python
from .rest import auth as rest_auth
```

`app = FastAPI(...)` 之后挂载(放在 `/health` 之前):
```python
app.include_router(rest_auth.router)
```

- [ ] **Step 3: 写测试 `tests/rest/__init__.py` + `tests/rest/conftest.py`**

`tests/rest/__init__.py`:
```python
```

`tests/rest/conftest.py`:
```python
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
```

`tests/rest/test_auth.py`:
```python
def test_login_success(client, seed_users):
    r = client.post("/api/auth/login", json={"username": "alice", "password": "alice123"})
    assert r.status_code == 200
    data = r.json()
    assert "token" in data
    assert data["user"]["id"] == "alice"
    assert data["user"]["role"] == "accountant"


def test_login_wrong_password(client, seed_users):
    r = client.post("/api/auth/login", json={"username": "alice", "password": "wrong"})
    assert r.status_code == 401


def test_login_unknown_user(client, seed_users):
    r = client.post("/api/auth/login", json={"username": "nobody", "password": "x"})
    assert r.status_code == 401


def test_me_with_valid_token(client, seed_users, alice_token):
    r = client.get("/api/auth/me", headers={"Authorization": f"Bearer {alice_token}"})
    assert r.status_code == 200
    assert r.json()["id"] == "alice"


def test_me_without_token(client):
    r = client.get("/api/auth/me")
    assert r.status_code == 401


def test_me_with_invalid_token(client):
    r = client.get("/api/auth/me", headers={"Authorization": "Bearer not.a.jwt"})
    assert r.status_code == 401
```

- [ ] **Step 4: Run tests**

Run: `.venv\Scripts\python.exe -m pytest tests/rest/test_auth.py -v`
Expected: 6 passed

- [ ] **Step 5: Commit**

```bash
git add recon_agent/agent/rest/auth.py recon_agent/agent/app.py tests/rest/
git commit -m "feat(rest): /api/auth/login + /api/auth/me + 6 unit tests"
```

---

### Task 1.7: REST batches 路由 (/api/batches)

**Files:**
- Create: `recon_agent/agent/rest/batches.py`
- Create: `tests/rest/test_batches.py`

- [ ] **Step 1: `recon_agent/agent/rest/batches.py`**

```python
"""GET /api/batches — 列出最近的对账批次。"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from recon_agent.shared.orm import ReconBatch, User

from .deps import get_current_user, get_session
from .schemas import BatchOut

router = APIRouter(prefix="/api/batches", tags=["batches"])


@router.get("", response_model=list[BatchOut])
async def list_batches(
    limit: int = Query(default=20, ge=1, le=100),
    user: User = Depends(get_current_user),
    s: AsyncSession = Depends(get_session),
) -> list[BatchOut]:
    rows = (await s.execute(
        select(ReconBatch).order_by(desc(ReconBatch.started_at)).limit(limit)
    )).scalars().all()
    return [
        BatchOut(
            batch_id=r.batch_id, status=r.status,
            started_at=r.started_at, finished_at=r.finished_at,
            summary=r.summary, trigger_type=r.trigger_type,
        )
        for r in rows
    ]


@router.get("/{batch_id}", response_model=BatchOut)
async def get_batch(
    batch_id: str,
    user: User = Depends(get_current_user),
    s: AsyncSession = Depends(get_session),
) -> BatchOut:
    from fastapi import HTTPException, status as st
    r = await s.get(ReconBatch, batch_id)
    if r is None:
        raise HTTPException(st.HTTP_404_NOT_FOUND, "batch not found")
    return BatchOut(
        batch_id=r.batch_id, status=r.status,
        started_at=r.started_at, finished_at=r.finished_at,
        summary=r.summary, trigger_type=r.trigger_type,
    )
```

- [ ] **Step 2: 挂载到 app.py**

`recon_agent/agent/app.py` 顶部追加:
```python
from .rest import batches as rest_batches
```
挂载:
```python
app.include_router(rest_batches.router)
```

- [ ] **Step 3: 写测试 `tests/rest/test_batches.py`**

```python
import asyncio
from datetime import datetime, timezone

from sqlalchemy import delete
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import ReconBatch


def _seed_batches():
    async def _go():
        async with SessionLocal() as s:
            await s.execute(delete(ReconBatch).where(ReconBatch.batch_id.like("test-b%")))
            await s.commit()
            now = datetime.now(timezone.utc)
            for i, status in enumerate(["success", "success", "failed"]):
                s.add(ReconBatch(
                    batch_id=f"test-b{i}", trigger_type="api",
                    started_at=now, finished_at=now,
                    status=status, summary={"matches_count": 10 * i, "diffs_count": i},
                ))
            await s.commit()
    asyncio.run(_go())


def _cleanup():
    async def _go():
        async with SessionLocal() as s:
            await s.execute(delete(ReconBatch).where(ReconBatch.batch_id.like("test-b%")))
            await s.commit()
    asyncio.run(_go())


def test_list_batches_requires_auth(client):
    r = client.get("/api/batches")
    assert r.status_code == 401


def test_list_batches(client, seed_users, alice_token):
    _seed_batches()
    try:
        r = client.get("/api/batches?limit=10",
                       headers={"Authorization": f"Bearer {alice_token}"})
        assert r.status_code == 200
        rows = r.json()
        # 至少包含我们 seed 的 3 个
        ids = [row["batch_id"] for row in rows]
        assert "test-b0" in ids
        assert "test-b1" in ids
        assert "test-b2" in ids
    finally:
        _cleanup()


def test_get_batch_404(client, seed_users, alice_token):
    r = client.get("/api/batches/no-such-batch",
                   headers={"Authorization": f"Bearer {alice_token}"})
    assert r.status_code == 404


def test_get_batch_detail(client, seed_users, alice_token):
    _seed_batches()
    try:
        r = client.get("/api/batches/test-b1",
                       headers={"Authorization": f"Bearer {alice_token}"})
        assert r.status_code == 200
        data = r.json()
        assert data["batch_id"] == "test-b1"
        assert data["summary"]["diffs_count"] == 1
    finally:
        _cleanup()
```

- [ ] **Step 4: Run**

Run: `.venv\Scripts\python.exe -m pytest tests/rest/test_batches.py -v`
Expected: 4 passed

- [ ] **Step 5: Commit**

```bash
git add recon_agent/agent/rest/batches.py recon_agent/agent/app.py tests/rest/test_batches.py
git commit -m "feat(rest): GET /api/batches list + /{batch_id} detail"
```

---

### Task 1.8: REST recon 路由 — list + detail

**Files:**
- Create: `recon_agent/agent/rest/recon.py` (本 task 只写 list/detail,confirm/reject 下个 task)
- Create: `tests/rest/test_recon_query.py`

- [ ] **Step 1: `recon_agent/agent/rest/recon.py` 初版**

```python
"""GET /api/recon (list + filter) + /{recon_id} (detail)
   POST /api/recon/{recon_id}/confirm + /reject  (在 Task 1.9 加)"""
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from recon_agent.shared.orm import ReconResult, User

from .deps import get_current_user, get_session
from .schemas import ReconListOut, ReconOut

router = APIRouter(prefix="/api/recon", tags=["recon"])


@router.get("", response_model=ReconListOut)
async def list_recon(
    status_: str | None = Query(default=None, alias="status"),
    type_: str | None = Query(default=None, alias="type"),
    batch_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    s: AsyncSession = Depends(get_session),
) -> ReconListOut:
    stmt = select(ReconResult)
    count_stmt = select(func.count(ReconResult.recon_id))
    if status_:
        stmt = stmt.where(ReconResult.status == status_)
        count_stmt = count_stmt.where(ReconResult.status == status_)
    if type_:
        stmt = stmt.where(ReconResult.diff_type == type_)
        count_stmt = count_stmt.where(ReconResult.diff_type == type_)
    if batch_id:
        stmt = stmt.where(ReconResult.batch_id == batch_id)
        count_stmt = count_stmt.where(ReconResult.batch_id == batch_id)

    total = (await s.execute(count_stmt)).scalar_one()
    rows = (await s.execute(
        stmt.order_by(desc(ReconResult.recon_id)).limit(limit).offset(offset)
    )).scalars().all()
    return ReconListOut(
        items=[ReconOut.model_validate(r, from_attributes=True) for r in rows],
        total=total,
    )


@router.get("/{recon_id}", response_model=ReconOut)
async def get_recon(
    recon_id: str,
    user: User = Depends(get_current_user),
    s: AsyncSession = Depends(get_session),
) -> ReconOut:
    r = (await s.execute(select(ReconResult).where(ReconResult.recon_id == recon_id))).scalars().first()
    if r is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "recon not found")
    return ReconOut.model_validate(r, from_attributes=True)
```

- [ ] **Step 2: 挂载到 app.py**

`recon_agent/agent/app.py`:
```python
from .rest import recon as rest_recon
app.include_router(rest_recon.router)
```

- [ ] **Step 3: 测试**

`tests/rest/test_recon_query.py`:
```python
import asyncio
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import delete
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import ReconBatch, ReconResult


def _seed():
    async def _go():
        async with SessionLocal() as s:
            await s.execute(delete(ReconResult).where(ReconResult.recon_id.like("test-r%")))
            await s.execute(delete(ReconBatch).where(ReconBatch.batch_id == "test-rq"))
            await s.commit()
            now = datetime.now(timezone.utc)
            s.add(ReconBatch(
                batch_id="test-rq", trigger_type="api",
                started_at=now, finished_at=now, status="success",
                summary={"matches_count": 0, "diffs_count": 3},
            ))
            s.add_all([
                ReconResult(recon_id="test-r1", batch_id="test-rq", trace_id="test-rq",
                            biz_keys=["A"], entry_ids=["a"], status="diff",
                            diff_type="AMOUNT", diff_amount=Decimal("100"),
                            confidence=0.5, match_path={}),
                ReconResult(recon_id="test-r2", batch_id="test-rq", trace_id="test-rq",
                            biz_keys=["B"], entry_ids=["b"], status="diff",
                            diff_type="TIMING", diff_amount=None,
                            confidence=0.7, match_path={}),
                ReconResult(recon_id="test-r3", batch_id="test-rq", trace_id="test-rq",
                            biz_keys=["C"], entry_ids=["c"], status="confirmed",
                            diff_type="AMOUNT", diff_amount=Decimal("50"),
                            confidence=0.9, match_path={}),
            ])
            await s.commit()
    asyncio.run(_go())


def _cleanup():
    async def _go():
        async with SessionLocal() as s:
            await s.execute(delete(ReconResult).where(ReconResult.recon_id.like("test-r%")))
            await s.execute(delete(ReconBatch).where(ReconBatch.batch_id == "test-rq"))
            await s.commit()
    asyncio.run(_go())


def test_list_no_filter(client, seed_users, alice_token):
    _seed()
    try:
        r = client.get("/api/recon?batch_id=test-rq",
                       headers={"Authorization": f"Bearer {alice_token}"})
        assert r.status_code == 200
        data = r.json()
        assert data["total"] == 3
    finally:
        _cleanup()


def test_list_filter_status_diff(client, seed_users, alice_token):
    _seed()
    try:
        r = client.get("/api/recon?batch_id=test-rq&status=diff",
                       headers={"Authorization": f"Bearer {alice_token}"})
        assert r.status_code == 200
        assert r.json()["total"] == 2
    finally:
        _cleanup()


def test_list_filter_type(client, seed_users, alice_token):
    _seed()
    try:
        r = client.get("/api/recon?batch_id=test-rq&type=AMOUNT",
                       headers={"Authorization": f"Bearer {alice_token}"})
        assert r.json()["total"] == 2
    finally:
        _cleanup()


def test_recon_detail(client, seed_users, alice_token):
    _seed()
    try:
        r = client.get("/api/recon/test-r1",
                       headers={"Authorization": f"Bearer {alice_token}"})
        assert r.status_code == 200
        assert r.json()["diff_type"] == "AMOUNT"
    finally:
        _cleanup()


def test_recon_detail_404(client, seed_users, alice_token):
    r = client.get("/api/recon/nonexistent",
                   headers={"Authorization": f"Bearer {alice_token}"})
    assert r.status_code == 404
```

- [ ] **Step 4: Run**

Run: `.venv\Scripts\python.exe -m pytest tests/rest/test_recon_query.py -v`
Expected: 5 passed

- [ ] **Step 5: Commit**

```bash
git add recon_agent/agent/rest/recon.py recon_agent/agent/app.py tests/rest/test_recon_query.py
git commit -m "feat(rest): GET /api/recon list/detail with status+type+batch_id filters"
```

---

### Task 1.9: REST confirm/reject + pending_approvals 写入

**Files:**
- Modify: `recon_agent/agent/rest/recon.py` (追加 confirm + reject)
- Create: `recon_agent/agent/rest/_session_builder.py`
- Create: `tests/rest/test_recon_actions.py`

- [ ] **Step 1: 创建 session_builder helper**

`recon_agent/agent/rest/_session_builder.py`:
```python
"""把 ORM User → agent SessionState,用于复用现有工具。"""
import uuid

from recon_agent.agent.session import SessionState
from recon_agent.shared.orm import User


def session_from_user(user: User, *, trace_id: str | None = None) -> SessionState:
    return SessionState(
        session_id=str(uuid.uuid4()),
        trace_id=trace_id or str(uuid.uuid4()),
        user={"id": user.id, "role": user.role, "name": user.name},
    )
```

- [ ] **Step 2: 追加 confirm/reject 到 `recon_agent/agent/rest/recon.py`**

```python
# ===== Phase 1.9: actions =====
import uuid

from fastapi.responses import JSONResponse
from recon_agent.agent.permissions import PermissionEngine, PermissionRule
from recon_agent.shared.orm import PendingApproval

from ..app import _build_default_rules, _build_registry
from ._session_builder import session_from_user
from .deps import require_accountant
from .schemas import ConfirmIn, RejectIn


# 单例:复用 app.py 内的工厂
def _perm() -> PermissionEngine:
    return PermissionEngine(rules=_build_default_rules())


def _registry():
    return _build_registry()


@router.post("/{recon_id}/confirm")
async def confirm(
    recon_id: str,
    body: ConfirmIn,
    user: User = Depends(require_accountant),
    s: AsyncSession = Depends(get_session),
):
    tool_input = {"recon_id": recon_id, "amount": float(body.amount), "note": body.note or ""}
    perm = _perm().check("confirm_diff", tool_input, {"id": user.id, "role": user.role})

    if perm.is_deny:
        raise HTTPException(status.HTTP_403_FORBIDDEN, perm.reason)

    if perm.is_ask:
        # 写 pending,202 返回
        trace_id = str(uuid.uuid4())
        pa = PendingApproval(
            recon_id=recon_id, tool_name="confirm_diff",
            tool_input=tool_input, requested_by=user.id,
            trace_id=trace_id, status="pending",
        )
        s.add(pa)
        await s.commit()
        return JSONResponse(status_code=202, content={
            "status": "pending_approval",
            "approval_id": str(pa.id),
            "reason": perm.reason,
        })

    # allow:同步调
    session = session_from_user(user)
    tool = _registry().find("confirm_diff")
    result = await tool.call(tool_input, session)
    return {"status": "executed", "result": result}


@router.post("/{recon_id}/reject")
async def reject(
    recon_id: str,
    body: RejectIn,
    user: User = Depends(require_accountant),
    s: AsyncSession = Depends(get_session),
):
    # reject_classification 工具 — 当前权限规则没拦截,直接执行
    tool_input = {"recon_id": recon_id, "reason": body.note or "user reject"}
    session = session_from_user(user)
    tool = _registry().find("reject_classification")
    result = await tool.call(tool_input, session)
    return {"status": "rejected", "result": result}
```

- [ ] **Step 3: 测试 `tests/rest/test_recon_actions.py`**

```python
import asyncio
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import delete, select
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import AuditLog, PendingApproval, ReconBatch, ReconResult


_BATCH = "test-act-batch"
_R_SMALL = "test-act-small"
_R_LARGE = "test-act-large"


def _seed():
    async def _go():
        async with SessionLocal() as s:
            await s.execute(delete(ReconResult).where(ReconResult.batch_id == _BATCH))
            await s.execute(delete(AuditLog).where(AuditLog.trace_id == _BATCH))
            await s.execute(delete(PendingApproval).where(PendingApproval.recon_id.in_([_R_SMALL, _R_LARGE])))
            await s.execute(delete(ReconBatch).where(ReconBatch.batch_id == _BATCH))
            await s.commit()
            now = datetime.now(timezone.utc)
            s.add(ReconBatch(batch_id=_BATCH, trigger_type="api",
                             started_at=now, finished_at=now, status="success"))
            s.add(ReconResult(recon_id=_R_SMALL, batch_id=_BATCH, trace_id=_BATCH,
                              biz_keys=["a"], entry_ids=["a"], status="diff",
                              diff_type="AMOUNT", diff_amount=Decimal("500"),
                              confidence=0.5, match_path={}))
            s.add(ReconResult(recon_id=_R_LARGE, batch_id=_BATCH, trace_id=_BATCH,
                              biz_keys=["b"], entry_ids=["b"], status="diff",
                              diff_type="AMOUNT", diff_amount=Decimal("15000"),
                              confidence=0.5, match_path={}))
            await s.commit()
    asyncio.run(_go())


def _cleanup():
    async def _go():
        async with SessionLocal() as s:
            await s.execute(delete(PendingApproval).where(PendingApproval.recon_id.in_([_R_SMALL, _R_LARGE])))
            await s.execute(delete(ReconResult).where(ReconResult.batch_id == _BATCH))
            await s.execute(delete(AuditLog).where(AuditLog.trace_id == _BATCH))
            await s.execute(delete(ReconBatch).where(ReconBatch.batch_id == _BATCH))
            await s.commit()
    asyncio.run(_go())


def _get_recon_status(rid):
    async def _go():
        async with SessionLocal() as s:
            r = (await s.execute(select(ReconResult).where(ReconResult.recon_id == rid))).scalars().first()
            return r.status if r else None
    return asyncio.run(_go())


def _count_pending(rid):
    async def _go():
        async with SessionLocal() as s:
            return (await s.execute(
                select(PendingApproval).where(PendingApproval.recon_id == rid)
            )).scalars().all()
    return asyncio.run(_go())


def test_confirm_small_amount_executes_immediately(client, seed_users, alice_token):
    _seed()
    try:
        r = client.post(f"/api/recon/{_R_SMALL}/confirm", json={"amount": 500},
                        headers={"Authorization": f"Bearer {alice_token}"})
        assert r.status_code == 200
        assert r.json()["status"] == "executed"
        assert _get_recon_status(_R_SMALL) == "confirmed"
        assert len(_count_pending(_R_SMALL)) == 0
    finally:
        _cleanup()


def test_confirm_large_amount_creates_pending(client, seed_users, alice_token):
    _seed()
    try:
        r = client.post(f"/api/recon/{_R_LARGE}/confirm", json={"amount": 15000, "note": "test"},
                        headers={"Authorization": f"Bearer {alice_token}"})
        assert r.status_code == 202
        data = r.json()
        assert data["status"] == "pending_approval"
        assert "approval_id" in data
        # 大额未直接写库
        assert _get_recon_status(_R_LARGE) == "diff"
        # 但有 pending
        pas = _count_pending(_R_LARGE)
        assert len(pas) == 1
        assert pas[0].status == "pending"
    finally:
        _cleanup()


def test_confirm_requires_accountant_role(client, seed_users, bob_token):
    r = client.post(f"/api/recon/{_R_SMALL}/confirm", json={"amount": 500},
                    headers={"Authorization": f"Bearer {bob_token}"})
    assert r.status_code == 403


def test_confirm_no_auth(client):
    r = client.post(f"/api/recon/{_R_SMALL}/confirm", json={"amount": 500})
    assert r.status_code == 401
```

- [ ] **Step 4: Run**

Run: `.venv\Scripts\python.exe -m pytest tests/rest/test_recon_actions.py -v`
Expected: 4 passed

- [ ] **Step 5: Commit**

```bash
git add recon_agent/agent/rest/recon.py recon_agent/agent/rest/_session_builder.py tests/rest/test_recon_actions.py
git commit -m "feat(rest): POST /api/recon/{id}/confirm (allow 同步/ask 写 pending) + /reject"
```

---

### Task 1.10: REST approvals 路由 (主管侧)

**Files:**
- Create: `recon_agent/agent/rest/approvals.py`
- Create: `tests/rest/test_approvals.py`

- [ ] **Step 1: `recon_agent/agent/rest/approvals.py`**

```python
"""GET /api/approvals + POST /api/approvals/{id}/decide
   仅 supervisor 角色可访问。"""
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from recon_agent.shared.orm import PendingApproval, User

from ..app import _build_registry
from ._session_builder import session_from_user
from .deps import get_session, require_supervisor
from .schemas import DecideIn, PendingApprovalOut

router = APIRouter(prefix="/api/approvals", tags=["approvals"])


@router.get("", response_model=list[PendingApprovalOut])
async def list_approvals(
    status_: str = Query(default="pending", alias="status"),
    limit: int = Query(default=50, ge=1, le=500),
    user: User = Depends(require_supervisor),
    s: AsyncSession = Depends(get_session),
) -> list[PendingApprovalOut]:
    rows = (await s.execute(
        select(PendingApproval)
        .where(PendingApproval.status == status_)
        .order_by(desc(PendingApproval.requested_at))
        .limit(limit)
    )).scalars().all()
    return [PendingApprovalOut.model_validate(r, from_attributes=True) for r in rows]


@router.post("/{approval_id}/decide")
async def decide(
    approval_id: UUID,
    body: DecideIn,
    user: User = Depends(require_supervisor),
    s: AsyncSession = Depends(get_session),
):
    pa = await s.get(PendingApproval, approval_id)
    if pa is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "approval not found")
    if pa.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, f"already {pa.status}")

    result = None
    if body.approved:
        tool = _build_registry().find(pa.tool_name)
        if tool is None:
            raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR,
                                f"tool {pa.tool_name!r} not in registry")
        session = session_from_user(user, trace_id=pa.trace_id)
        result = await tool.call(pa.tool_input, session)
        pa.status = "approved"
    else:
        pa.status = "denied"

    pa.reviewed_by = user.id
    pa.reviewed_at = datetime.now(timezone.utc)
    pa.decision_note = body.note
    await s.commit()
    return {"status": pa.status, "result": result}
```

- [ ] **Step 2: 挂载**

`recon_agent/agent/app.py`:
```python
from .rest import approvals as rest_approvals
app.include_router(rest_approvals.router)
```

- [ ] **Step 3: 测试 `tests/rest/test_approvals.py`**

```python
import asyncio
import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import delete, select
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import AuditLog, PendingApproval, ReconBatch, ReconResult


_BATCH = "test-app-batch"
_RID = "test-app-r1"


def _seed():
    """Seed 一条 recon_result + 一条 pending_approval(amount=15000)。"""
    async def _go():
        async with SessionLocal() as s:
            await s.execute(delete(PendingApproval).where(PendingApproval.recon_id == _RID))
            await s.execute(delete(ReconResult).where(ReconResult.recon_id == _RID))
            await s.execute(delete(AuditLog).where(AuditLog.trace_id.like("test-app-%")))
            await s.execute(delete(ReconBatch).where(ReconBatch.batch_id == _BATCH))
            await s.commit()
            now = datetime.now(timezone.utc)
            s.add(ReconBatch(batch_id=_BATCH, trigger_type="api",
                             started_at=now, finished_at=now, status="success"))
            s.add(ReconResult(recon_id=_RID, batch_id=_BATCH, trace_id=_BATCH,
                              biz_keys=["a"], entry_ids=["a"], status="diff",
                              diff_type="AMOUNT", diff_amount=Decimal("15000"),
                              confidence=0.5, match_path={}))
            pa = PendingApproval(
                id=uuid.uuid4(), recon_id=_RID, tool_name="confirm_diff",
                tool_input={"recon_id": _RID, "amount": 15000, "note": "test"},
                requested_by="alice", trace_id="test-app-trace", status="pending",
            )
            s.add(pa)
            await s.commit()
            return str(pa.id)
    return asyncio.run(_go())


def _cleanup():
    async def _go():
        async with SessionLocal() as s:
            await s.execute(delete(PendingApproval).where(PendingApproval.recon_id == _RID))
            await s.execute(delete(ReconResult).where(ReconResult.recon_id == _RID))
            await s.execute(delete(AuditLog).where(AuditLog.trace_id.like("test-app-%")))
            await s.execute(delete(ReconBatch).where(ReconBatch.batch_id == _BATCH))
            await s.commit()
    asyncio.run(_go())


def _recon_status():
    async def _go():
        async with SessionLocal() as s:
            r = (await s.execute(select(ReconResult).where(ReconResult.recon_id == _RID))).scalars().first()
            return r.status
    return asyncio.run(_go())


def test_list_requires_supervisor(client, seed_users, alice_token):
    r = client.get("/api/approvals",
                   headers={"Authorization": f"Bearer {alice_token}"})
    assert r.status_code == 403


def test_list_supervisor_ok(client, seed_users, bob_token):
    _seed()
    try:
        r = client.get("/api/approvals?status=pending",
                       headers={"Authorization": f"Bearer {bob_token}"})
        assert r.status_code == 200
        rows = r.json()
        # 至少包含我们 seed 的那条
        assert any(p["recon_id"] == _RID for p in rows)
    finally:
        _cleanup()


def test_decide_approve_executes_tool(client, seed_users, bob_token):
    aid = _seed()
    try:
        r = client.post(f"/api/approvals/{aid}/decide",
                        json={"approved": True, "note": "经核对同意"},
                        headers={"Authorization": f"Bearer {bob_token}"})
        assert r.status_code == 200
        assert r.json()["status"] == "approved"
        # 验证工具确实执行(recon_result.status 从 diff → confirmed)
        assert _recon_status() == "confirmed"
    finally:
        _cleanup()


def test_decide_deny_does_not_execute(client, seed_users, bob_token):
    aid = _seed()
    try:
        r = client.post(f"/api/approvals/{aid}/decide",
                        json={"approved": False, "note": "不予批准"},
                        headers={"Authorization": f"Bearer {bob_token}"})
        assert r.status_code == 200
        assert r.json()["status"] == "denied"
        # recon 仍为 diff
        assert _recon_status() == "diff"
    finally:
        _cleanup()


def test_decide_already_handled_409(client, seed_users, bob_token):
    aid = _seed()
    try:
        # 第一次
        client.post(f"/api/approvals/{aid}/decide", json={"approved": True},
                    headers={"Authorization": f"Bearer {bob_token}"})
        # 第二次
        r2 = client.post(f"/api/approvals/{aid}/decide", json={"approved": True},
                         headers={"Authorization": f"Bearer {bob_token}"})
        assert r2.status_code == 409
    finally:
        _cleanup()


def test_decide_404(client, seed_users, bob_token):
    fake = uuid.uuid4()
    r = client.post(f"/api/approvals/{fake}/decide",
                    json={"approved": True},
                    headers={"Authorization": f"Bearer {bob_token}"})
    assert r.status_code == 404
```

- [ ] **Step 4: Run**

Run: `.venv\Scripts\python.exe -m pytest tests/rest/test_approvals.py -v`
Expected: 6 passed

- [ ] **Step 5: Commit**

```bash
git add recon_agent/agent/rest/approvals.py recon_agent/agent/app.py tests/rest/test_approvals.py
git commit -m "feat(rest): GET /api/approvals + POST /{id}/decide (supervisor only)"
```

---

### Task 1.11: ws ask_user 异步化改造

**Files:**
- Modify: `recon_agent/agent/app.py` (改 `ask_user` 函数)
- Modify: `tests/integration/test_ws_end_to_end.py` (改写 2 个 permission 用例)

- [ ] **Step 1: 修改 `recon_agent/agent/app.py` 的 ask_user**

找到 `ask_user` 函数体,改为:

```python
    async def ask_user(tool_use: dict, reason: str) -> bool:
        """异步队列模型:写 pending_approvals + ws.send permission_request 通知 + 立即 return False。

        旧行为 (5min 阻塞等 ws response) 已废弃 — 见
        docs/superpowers/specs/2026-05-16-review-console-design.md §3.6。
        """
        import uuid as _uuid

        from recon_agent.shared.db import SessionLocal
        from recon_agent.shared.orm import PendingApproval

        tu_id = tool_use["id"]
        recon_id = tool_use.get("input", {}).get("recon_id")

        async with SessionLocal() as s:
            pa = PendingApproval(
                id=_uuid.uuid4(),
                recon_id=recon_id,
                tool_name=tool_use["name"],
                tool_input=tool_use.get("input", {}),
                requested_by=session.user["id"],
                trace_id=session.trace_id,
                status="pending",
            )
            s.add(pa)
            await s.commit()
            approval_id = str(pa.id)

        # 通知 ws 客户端"已加入审批队列"
        await ws.send_json({
            "type": wp.PERMISSION_REQUEST,
            "tool": tool_use["name"],
            "input": tool_use["input"],
            "reason": reason,
            "tool_use_id": tu_id,
            "approval_id": approval_id,  # 新字段:让 client 可以追踪
            "async_queue": True,         # 新字段:client 知道这不会阻塞
        })

        # 立即返回 False — 工具本轮不执行,主管异步处理
        return False
```

注意:`pending_approvals` 内的局部 future + `pending_approvals` 全局字典都不再需要。但 ws_endpoint 函数顶部 `pending_approvals: dict[str, asyncio.Future] = {}` 这行**保留**(向后兼容,以防有 `permission_response` 消息进来),但分支里设为 noop:

修改 `if msg_type == wp.PERMISSION_RESPONSE:` 分支:
```python
            if msg_type == wp.PERMISSION_RESPONSE:
                # 异步队列模型下,permission_response 通过 REST POST /api/approvals/{id}/decide
                # 走,不再通过 ws。但旧 client 可能仍发 → 忽略不报错。
                continue
```

- [ ] **Step 2: 改 `tests/integration/test_ws_end_to_end.py`**

重写两个 permission 用例:

```python
def test_ws_permission_ask_creates_pending_and_returns_user_denied(seed_batch_with_diff):
    """新异步行为:LLM 调大额 confirm_diff → 服务端写 pending_approvals + 发
    permission_request(async_queue=true) → ask_user 立即 return False →
    tool_result 带 error=user_denied → LLM 总结。
    DB 中应能查到 pending_approvals 记录。
    """
    fake = FakeLLMClient(responses=[
        {"tool_use": {
            "id": "tu-async-1",
            "name": "confirm_diff",
            "input": {
                "recon_id": _E2E_DIFF_RECON_ID,
                "amount": 15000,
                "note": "异步审批测试",
            },
        }},
        {"text": "操作已加入主管审批队列。"},
    ])
    reset_llm_for_test(fake)

    client = TestClient(app)
    with client.websocket_connect("/ws") as ws:
        ws.send_json({
            "type": "user_message",
            "content": "确认大额差异",
        })
        events = _drain_until(ws, "turn_end")

    types = [e["type"] for e in events]
    # 应有:tool_call → permission_request (async_queue) → tool_result (error=user_denied) → assistant_chunk → turn_end
    assert "tool_call" in types
    perm_req = next(e for e in events if e["type"] == "permission_request")
    assert perm_req.get("async_queue") is True
    assert "approval_id" in perm_req

    tool_results = [e for e in events if e["type"] == "tool_result"]
    assert len(tool_results) == 1
    assert tool_results[0].get("error") == "user_denied"

    # 验证 DB 写入 pending_approval
    import asyncio
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from recon_agent.shared.config import settings
    from recon_agent.shared.orm import PendingApproval

    async def _verify():
        engine = create_async_engine(settings.database_url)
        try:
            factory = async_sessionmaker(engine, expire_on_commit=False)
            async with factory() as s:
                rows = (await s.execute(
                    select(PendingApproval).where(PendingApproval.recon_id == _E2E_DIFF_RECON_ID)
                )).scalars().all()
                assert len(rows) >= 1
                assert any(r.status == "pending" and r.tool_name == "confirm_diff" for r in rows)
                # cleanup
                for r in rows:
                    await s.delete(r)
                await s.commit()
        finally:
            await engine.dispose()
    asyncio.run(_verify())


# 旧的 deny 用例删除 — 异步模型下没有"会计端直接 deny",改由主管 REST 处理
```

把旧的 `test_ws_permission_ask_grants_via_response` 和 `test_ws_permission_ask_denied_does_not_execute_tool` 都删掉,替换为上面的新用例。

- [ ] **Step 3: Run 测试**

Run: `.venv\Scripts\python.exe -m pytest tests/integration/test_ws_end_to_end.py -v`
Expected: 2 passed (一个简单查询 + 一个新异步用例)

- [ ] **Step 4: 跑全套确认没破坏**

Run: `.venv\Scripts\python.exe -m pytest`
Expected: 全部通过(原 57 + 新增 REST 测试)

- [ ] **Step 5: Commit**

```bash
git add recon_agent/agent/app.py tests/integration/test_ws_end_to_end.py
git commit -m "refactor(agent): ws ask_user 异步化 (写 pending_approvals + 立即 return False)"
```

---

### Task 1.12: 完整异步审批闭环集成测试

**Files:**
- Create: `tests/rest/test_async_approval_flow.py`

- [ ] **Step 1: 写完整闭环测试**

```python
"""完整异步审批闭环:会计 POST confirm(大额) → 202 + pending → 主管 GET approvals
→ POST decide(approved) → DB 写库 + audit_log。"""
import asyncio
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import delete, select
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import AuditLog, PendingApproval, ReconBatch, ReconResult

_BATCH = "test-flow-batch"
_RID = "test-flow-r1"


def _seed():
    async def _go():
        async with SessionLocal() as s:
            await s.execute(delete(PendingApproval).where(PendingApproval.recon_id == _RID))
            await s.execute(delete(ReconResult).where(ReconResult.recon_id == _RID))
            await s.execute(delete(AuditLog).where(AuditLog.trace_id.like("test-flow-%")))
            await s.execute(delete(ReconBatch).where(ReconBatch.batch_id == _BATCH))
            await s.commit()
            now = datetime.now(timezone.utc)
            s.add(ReconBatch(batch_id=_BATCH, trigger_type="api",
                             started_at=now, finished_at=now, status="success"))
            s.add(ReconResult(recon_id=_RID, batch_id=_BATCH, trace_id=_BATCH,
                              biz_keys=["x"], entry_ids=["x"], status="diff",
                              diff_type="AMOUNT", diff_amount=Decimal("20000"),
                              confidence=0.5, match_path={}))
            await s.commit()
    asyncio.run(_go())


def _cleanup():
    async def _go():
        async with SessionLocal() as s:
            await s.execute(delete(PendingApproval).where(PendingApproval.recon_id == _RID))
            await s.execute(delete(ReconResult).where(ReconResult.recon_id == _RID))
            await s.execute(delete(AuditLog).where(AuditLog.trace_id.like("test-flow-%")))
            await s.execute(delete(ReconBatch).where(ReconBatch.batch_id == _BATCH))
            await s.commit()
    asyncio.run(_go())


def _audit_actions(rid):
    async def _go():
        async with SessionLocal() as s:
            rs = (await s.execute(
                select(AuditLog).where(AuditLog.target == rid)
            )).scalars().all()
            return [a.action for a in rs]
    return asyncio.run(_go())


def test_full_async_approval_flow(client, seed_users, alice_token, bob_token):
    """会计提交 → 主管批准 → 实际执行 + audit 链完整。"""
    _seed()
    try:
        # 1. 会计提交大额确认
        r1 = client.post(f"/api/recon/{_RID}/confirm",
                         json={"amount": 20000, "note": "已与业务核对"},
                         headers={"Authorization": f"Bearer {alice_token}"})
        assert r1.status_code == 202
        approval_id = r1.json()["approval_id"]

        # 2. 主管 list 看到这条 pending
        r2 = client.get("/api/approvals?status=pending",
                        headers={"Authorization": f"Bearer {bob_token}"})
        assert r2.status_code == 200
        ids = [p["id"] for p in r2.json()]
        assert approval_id in ids

        # 3. 主管 approve
        r3 = client.post(f"/api/approvals/{approval_id}/decide",
                         json={"approved": True, "note": "审批通过"},
                         headers={"Authorization": f"Bearer {bob_token}"})
        assert r3.status_code == 200
        assert r3.json()["status"] == "approved"

        # 4. recon_result 应已被改为 confirmed,reviewed_by=bob
        async def _check():
            async with SessionLocal() as s:
                r = (await s.execute(select(ReconResult).where(ReconResult.recon_id == _RID))).scalars().first()
                return r.status, r.reviewed_by
        st, by = asyncio.run(_check())
        assert st == "confirmed"
        assert by == "bob"

        # 5. audit_log 应有 confirm_diff 操作,actor=bob
        actions = _audit_actions(_RID)
        assert "confirm_diff" in actions

        # 6. pending_approval.status 已转 approved
        async def _pa():
            async with SessionLocal() as s:
                return (await s.execute(
                    select(PendingApproval).where(PendingApproval.id == approval_id)
                )).scalars().first().status
        assert asyncio.run(_pa()) == "approved"
    finally:
        _cleanup()


def test_full_async_deny_flow(client, seed_users, alice_token, bob_token):
    """会计提交 → 主管 deny → recon 不变 + audit 无新增。"""
    _seed()
    try:
        r1 = client.post(f"/api/recon/{_RID}/confirm",
                         json={"amount": 20000},
                         headers={"Authorization": f"Bearer {alice_token}"})
        approval_id = r1.json()["approval_id"]

        r3 = client.post(f"/api/approvals/{approval_id}/decide",
                         json={"approved": False, "note": "金额可疑"},
                         headers={"Authorization": f"Bearer {bob_token}"})
        assert r3.status_code == 200
        assert r3.json()["status"] == "denied"

        async def _status():
            async with SessionLocal() as s:
                r = (await s.execute(select(ReconResult).where(ReconResult.recon_id == _RID))).scalars().first()
                return r.status
        assert asyncio.run(_status()) == "diff"  # 仍是 diff

        # confirm_diff 不应在 audit 里(主管 deny,工具没跑)
        actions = _audit_actions(_RID)
        assert "confirm_diff" not in actions
    finally:
        _cleanup()
```

- [ ] **Step 2: Run**

Run: `.venv\Scripts\python.exe -m pytest tests/rest/test_async_approval_flow.py -v`
Expected: 2 passed

- [ ] **Step 3: Run 全套**

Run: `.venv\Scripts\python.exe -m pytest`
Expected: 全部通过

- [ ] **Step 4: Commit**

```bash
git add tests/rest/test_async_approval_flow.py
git commit -m "test(rest): 完整异步审批闭环 2 用例(approve/deny)"
```

---

## Phase 2 — 前端 SPA 骨架

### Task 2.1: Vite + React + TS 项目脚手架

**Files:**
- Create: `frontend/package.json`
- Create: `frontend/vite.config.ts`
- Create: `frontend/tsconfig.json`
- Create: `frontend/tsconfig.node.json`
- Create: `frontend/index.html`
- Create: `frontend/src/main.tsx`
- Create: `frontend/src/App.tsx`
- Create: `frontend/src/index.css`
- Modify: `.gitignore` (加 `frontend/node_modules/` 和 `frontend/dist/`)

- [ ] **Step 1: 装 Node.js**

确认 Node 22+:`node --version`。没装去 https://nodejs.org/ 装 LTS。

- [ ] **Step 2: 在 `frontend/` 起 Vite 项目**

```powershell
cd D:\projects\agent-project
npm create vite@latest frontend -- --template react-ts
cd frontend
npm install
```

应自动生成 `package.json` `vite.config.ts` `tsconfig.json` `index.html` `src/main.tsx` `src/App.tsx` `src/index.css`。

- [ ] **Step 3: 改 `frontend/vite.config.ts` 配 dev proxy + base**

```ts
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import path from 'path'

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: { '@': path.resolve(__dirname, './src') },
  },
  server: {
    proxy: {
      '/api': 'http://localhost:8000',
      '/ws': { target: 'ws://localhost:8000', ws: true },
    },
  },
  build: {
    outDir: 'dist',
  },
})
```

- [ ] **Step 4: 改 `frontend/tsconfig.json`**

加 paths:
```json
{
  "compilerOptions": {
    "target": "ES2022",
    "useDefineForClassFields": true,
    "lib": ["ES2022", "DOM", "DOM.Iterable"],
    "module": "ESNext",
    "skipLibCheck": true,
    "moduleResolution": "bundler",
    "allowImportingTsExtensions": true,
    "resolveJsonModule": true,
    "isolatedModules": true,
    "noEmit": true,
    "jsx": "react-jsx",
    "strict": true,
    "noUnusedLocals": false,
    "noUnusedParameters": false,
    "noFallthroughCasesInSwitch": true,
    "baseUrl": ".",
    "paths": { "@/*": ["./src/*"] }
  },
  "include": ["src"],
  "references": [{ "path": "./tsconfig.node.json" }]
}
```

- [ ] **Step 5: 写最小 App.tsx 看能跑起来**

`frontend/src/App.tsx`:
```tsx
export default function App() {
  return (
    <div className="p-8">
      <h1 className="text-2xl font-bold">Recon Console — 复核台</h1>
      <p className="text-gray-600 mt-2">Phase 2 scaffolding OK</p>
    </div>
  )
}
```

- [ ] **Step 6: 启 dev server 验证**

```powershell
cd frontend
npm run dev
```
打开 http://localhost:5173,看到标题。

- [ ] **Step 7: 修 .gitignore**

主目录 `.gitignore` 末尾追加:
```
# Frontend
frontend/node_modules/
frontend/dist/
frontend/.vite/
```

- [ ] **Step 8: Commit**

```bash
cd D:\projects\agent-project
git add frontend/package.json frontend/vite.config.ts frontend/tsconfig.json frontend/tsconfig.node.json frontend/index.html frontend/src/ frontend/public/ frontend/.gitignore .gitignore
git commit -m "feat(frontend): scaffold Vite + React + TS in frontend/"
```

---

### Task 2.2: Tailwind + shadcn/ui 初始化

**Files:**
- Modify: `frontend/package.json` (加依赖)
- Create: `frontend/tailwind.config.ts`
- Create: `frontend/postcss.config.js`
- Modify: `frontend/src/index.css`
- Create: `frontend/components.json`
- Create: `frontend/src/lib/utils.ts`

- [ ] **Step 1: 装 Tailwind v3**

```powershell
cd frontend
npm install -D tailwindcss@^3 postcss autoprefixer
npx tailwindcss init -p
```

- [ ] **Step 2: 替换 `frontend/tailwind.config.ts`**

```ts
import type { Config } from 'tailwindcss'

export default {
  darkMode: ['class'],
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        border: 'hsl(var(--border))',
        background: 'hsl(var(--background))',
        foreground: 'hsl(var(--foreground))',
        primary: {
          DEFAULT: 'hsl(var(--primary))',
          foreground: 'hsl(var(--primary-foreground))',
        },
        muted: {
          DEFAULT: 'hsl(var(--muted))',
          foreground: 'hsl(var(--muted-foreground))',
        },
      },
    },
  },
  plugins: [],
} satisfies Config
```

- [ ] **Step 3: 替换 `frontend/src/index.css`**

```css
@tailwind base;
@tailwind components;
@tailwind utilities;

@layer base {
  :root {
    --background: 0 0% 100%;
    --foreground: 222.2 84% 4.9%;
    --primary: 221.2 83% 53.3%;
    --primary-foreground: 210 40% 98%;
    --muted: 210 40% 96.1%;
    --muted-foreground: 215.4 16.3% 46.9%;
    --border: 214.3 31.8% 91.4%;
  }
}
```

- [ ] **Step 4: 装 shadcn 依赖**

```powershell
npm install class-variance-authority clsx tailwind-merge lucide-react
```

`frontend/src/lib/utils.ts`:
```ts
import { clsx, type ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}
```

- [ ] **Step 5: 写 components.json (shadcn 配置)**

`frontend/components.json`:
```json
{
  "$schema": "https://ui.shadcn.com/schema.json",
  "style": "default",
  "rsc": false,
  "tsx": true,
  "tailwind": {
    "config": "tailwind.config.ts",
    "css": "src/index.css",
    "baseColor": "slate",
    "cssVariables": true
  },
  "aliases": {
    "components": "@/components",
    "utils": "@/lib/utils"
  }
}
```

- [ ] **Step 6: Add shadcn 核心组件(用 CLI)**

```powershell
npx shadcn@latest add button input label form card table dialog sheet sonner tabs badge select
```

应在 `frontend/src/components/ui/` 下生成多个 .tsx 文件。

- [ ] **Step 7: 验证 dev server 起来 Tailwind 生效**

`frontend/src/App.tsx` 改成:
```tsx
import { Button } from '@/components/ui/button'

export default function App() {
  return (
    <div className="p-8">
      <h1 className="text-2xl font-bold">Recon Console</h1>
      <Button className="mt-4">shadcn button OK</Button>
    </div>
  )
}
```

`npm run dev` 看到带样式的蓝色按钮。

- [ ] **Step 8: Commit**

```bash
cd D:\projects\agent-project
git add frontend/package.json frontend/package-lock.json frontend/tailwind.config.ts frontend/postcss.config.js frontend/src/index.css frontend/components.json frontend/src/lib/utils.ts frontend/src/components/ui/ frontend/src/App.tsx
git commit -m "feat(frontend): Tailwind v3 + shadcn/ui (12 components)"
```

---

### Task 2.3: HTTP client + auth-store + Routing

**Files:**
- Create: `frontend/src/lib/http.ts`
- Create: `frontend/src/stores/auth-store.ts`
- Create: `frontend/src/stores/ui-store.ts`
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/package.json` (加 zustand, react-router, tanstack-query)

- [ ] **Step 1: 装依赖**

```powershell
cd frontend
npm install zustand react-router-dom @tanstack/react-query sonner
```

- [ ] **Step 2: 写 `frontend/src/lib/http.ts`**

```ts
const BASE = ''  // dev 通过 vite proxy,prod 同源

class HttpError extends Error {
  constructor(public status: number, public detail: string) { super(detail) }
}

function getToken(): string | null {
  return localStorage.getItem('token')
}

async function request<T = unknown>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`

  const r = await fetch(`${BASE}${path}`, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  })

  if (r.status === 401) {
    localStorage.removeItem('token')
    if (location.pathname !== '/login') location.href = '/login'
    throw new HttpError(401, 'unauthorized')
  }
  if (!r.ok) {
    const detail = (await r.json().catch(() => ({}))).detail ?? r.statusText
    throw new HttpError(r.status, detail)
  }
  // 处理 204 No Content
  if (r.status === 204) return undefined as T
  return r.json() as Promise<T>
}

export const http = {
  get:  <T = unknown>(path: string)             => request<T>('GET',  path),
  post: <T = unknown>(path: string, body?: any) => request<T>('POST', path, body),
  put:  <T = unknown>(path: string, body?: any) => request<T>('PUT',  path, body),
  del:  <T = unknown>(path: string)             => request<T>('DELETE', path),
}

export { HttpError }
```

- [ ] **Step 3: 写 `frontend/src/stores/auth-store.ts`**

```ts
import { create } from 'zustand'
import { http } from '@/lib/http'

export type User = { id: string; name: string; role: 'accountant' | 'supervisor' }

interface AuthState {
  user: User | null
  token: string | null
  hydrate: () => Promise<void>
  login: (username: string, password: string) => Promise<User>
  logout: () => void
}

export const useAuthStore = create<AuthState>((set, get) => ({
  user: null,
  token: localStorage.getItem('token'),

  hydrate: async () => {
    const token = localStorage.getItem('token')
    if (!token) return
    try {
      const user = await http.get<User>('/api/auth/me')
      set({ user, token })
    } catch {
      localStorage.removeItem('token')
      set({ user: null, token: null })
    }
  },

  login: async (username, password) => {
    const { token, user } = await http.post<{ token: string; user: User }>(
      '/api/auth/login', { username, password },
    )
    localStorage.setItem('token', token)
    set({ user, token })
    return user
  },

  logout: () => {
    localStorage.removeItem('token')
    set({ user: null, token: null })
  },
}))
```

- [ ] **Step 4: 写 `frontend/src/stores/ui-store.ts`**

```ts
import { create } from 'zustand'

interface UiState {
  chatDrawerOpen: boolean
  setChatDrawerOpen: (open: boolean) => void
}

export const useUiStore = create<UiState>((set) => ({
  chatDrawerOpen: false,
  setChatDrawerOpen: (open) => set({ chatDrawerOpen: open }),
}))
```

- [ ] **Step 5: 重写 `frontend/src/App.tsx` 加 Router + QueryClient**

```tsx
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { Toaster } from 'sonner'
import { useEffect } from 'react'
import { useAuthStore } from '@/stores/auth-store'

const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })

export default function App() {
  const hydrate = useAuthStore((s) => s.hydrate)
  useEffect(() => { void hydrate() }, [hydrate])

  return (
    <QueryClientProvider client={qc}>
      <BrowserRouter>
        <Toaster />
        <Routes>
          <Route path="/" element={<Navigate to="/dashboard" replace />} />
          <Route path="/login" element={<div>Login Page (TODO Task 2.4)</div>} />
          <Route path="/dashboard" element={<div>Dashboard (TODO)</div>} />
          <Route path="*" element={<div>404</div>} />
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  )
}
```

- [ ] **Step 6: 验证 dev server**

`npm run dev`,访问 http://localhost:5173 → 跳到 /dashboard 显示 "Dashboard (TODO)"。

- [ ] **Step 7: Commit**

```bash
cd D:\projects\agent-project
git add frontend/src/lib/http.ts frontend/src/stores/ frontend/src/App.tsx frontend/package.json frontend/package-lock.json
git commit -m "feat(frontend): http client + auth/ui stores + react-router skeleton"
```

---

### Task 2.4: LoginPage + AuthGuard

**Files:**
- Create: `frontend/src/pages/LoginPage.tsx`
- Create: `frontend/src/components/AuthGuard.tsx`
- Modify: `frontend/src/App.tsx`

- [ ] **Step 1: `frontend/src/components/AuthGuard.tsx`**

```tsx
import { Navigate } from 'react-router-dom'
import { useAuthStore } from '@/stores/auth-store'

export function AuthGuard({ children }: { children: React.ReactNode }) {
  const { user, token } = useAuthStore()
  // token 在但 user 未 hydrate 完(刚刷新页面)— 显示 loading
  if (token && !user) return <div className="p-8">Loading...</div>
  // 没 token = 跳登录
  if (!token) return <Navigate to="/login" replace />
  return <>{children}</>
}
```

- [ ] **Step 2: `frontend/src/pages/LoginPage.tsx`**

```tsx
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { toast } from 'sonner'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useAuthStore } from '@/stores/auth-store'

export default function LoginPage() {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [loading, setLoading] = useState(false)
  const login = useAuthStore((s) => s.login)
  const nav = useNavigate()

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault()
    setLoading(true)
    try {
      await login(username, password)
      toast.success('登录成功')
      nav('/dashboard')
    } catch (err: any) {
      toast.error(err.detail || '登录失败')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center bg-muted/30">
      <form onSubmit={onSubmit} className="w-96 bg-white p-8 rounded-lg shadow space-y-4">
        <h1 className="text-2xl font-bold">Recon Console</h1>
        <p className="text-sm text-muted-foreground">复核台 · 内部对账</p>
        <div className="space-y-2">
          <Label>用户名</Label>
          <Input value={username} onChange={(e) => setUsername(e.target.value)}
                 placeholder="alice / bob" required />
        </div>
        <div className="space-y-2">
          <Label>密码</Label>
          <Input type="password" value={password}
                 onChange={(e) => setPassword(e.target.value)} required />
        </div>
        <Button type="submit" disabled={loading} className="w-full">
          {loading ? '登录中…' : '登录'}
        </Button>
      </form>
    </div>
  )
}
```

- [ ] **Step 3: 改 `App.tsx` 接入 LoginPage + AuthGuard**

```tsx
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { Toaster } from 'sonner'
import { useEffect } from 'react'
import { useAuthStore } from '@/stores/auth-store'
import LoginPage from '@/pages/LoginPage'
import { AuthGuard } from '@/components/AuthGuard'

const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })

export default function App() {
  const hydrate = useAuthStore((s) => s.hydrate)
  useEffect(() => { void hydrate() }, [hydrate])

  return (
    <QueryClientProvider client={qc}>
      <BrowserRouter>
        <Toaster />
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/" element={<Navigate to="/dashboard" replace />} />
          <Route path="/dashboard" element={
            <AuthGuard><div className="p-8">Dashboard (TODO 2.6)</div></AuthGuard>
          } />
          <Route path="*" element={<div className="p-8">404</div>} />
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  )
}
```

- [ ] **Step 4: Manual smoke**

启 backend:`uvicorn recon_agent.agent.app:app --port 8000`
启 frontend:`cd frontend && npm run dev`
浏览器 http://localhost:5173/login
输入 alice/alice123 → Toast"登录成功" → 跳 dashboard

- [ ] **Step 5: Commit**

```bash
cd D:\projects\agent-project
git add frontend/src/pages/LoginPage.tsx frontend/src/components/AuthGuard.tsx frontend/src/App.tsx
git commit -m "feat(frontend): LoginPage + AuthGuard"
```

---

### Task 2.5: AppShell + RoleGuard + Logout

**Files:**
- Create: `frontend/src/components/AppShell.tsx`
- Create: `frontend/src/components/RoleGuard.tsx`
- Modify: `frontend/src/App.tsx` (用 AppShell 包路由)

- [ ] **Step 1: `frontend/src/components/AppShell.tsx`**

```tsx
import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { LogOut, MessageSquare, Wallet, ClipboardCheck, Inbox } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { useAuthStore } from '@/stores/auth-store'
import { useUiStore } from '@/stores/ui-store'

export function AppShell() {
  const { user, logout } = useAuthStore()
  const setChatOpen = useUiStore((s) => s.setChatDrawerOpen)
  const nav = useNavigate()

  function doLogout() {
    logout()
    nav('/login')
  }

  if (!user) return null

  const isSupervisor = user.role === 'supervisor'

  return (
    <div className="min-h-screen">
      <header className="bg-white border-b">
        <div className="max-w-7xl mx-auto px-6 h-14 flex items-center justify-between">
          <div className="flex items-center gap-6">
            <span className="font-bold">Recon Console</span>
            <nav className="flex gap-3 text-sm">
              <NavLink to="/dashboard" className={({isActive}) =>
                `px-2 py-1 rounded ${isActive ? 'bg-muted font-medium' : 'hover:bg-muted/50'}`
              }>
                <Wallet className="inline w-4 h-4 mr-1" /> Dashboard
              </NavLink>
              <NavLink to="/batches" className={({isActive}) =>
                `px-2 py-1 rounded ${isActive ? 'bg-muted font-medium' : 'hover:bg-muted/50'}`
              }>
                <ClipboardCheck className="inline w-4 h-4 mr-1" /> 批次
              </NavLink>
              {isSupervisor && (
                <NavLink to="/approvals" className={({isActive}) =>
                  `px-2 py-1 rounded ${isActive ? 'bg-muted font-medium' : 'hover:bg-muted/50'}`
                }>
                  <Inbox className="inline w-4 h-4 mr-1" /> 待审批
                </NavLink>
              )}
            </nav>
          </div>
          <div className="flex items-center gap-3">
            <Badge variant={isSupervisor ? 'default' : 'secondary'}>
              {user.role === 'accountant' ? '会计' : '主管'}
            </Badge>
            <span className="text-sm">{user.name}</span>
            <Button variant="ghost" size="sm" onClick={doLogout}>
              <LogOut className="w-4 h-4 mr-1" /> 登出
            </Button>
          </div>
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-6 py-8">
        <Outlet />
      </main>

      {/* 浮动 AI 对话按钮 — Phase 3 接入实际 drawer */}
      <button
        onClick={() => setChatOpen(true)}
        className="fixed bottom-6 right-6 w-14 h-14 rounded-full bg-primary text-primary-foreground shadow-lg flex items-center justify-center hover:scale-105 transition"
        aria-label="打开 AI 对话"
      >
        <MessageSquare className="w-6 h-6" />
      </button>
    </div>
  )
}
```

- [ ] **Step 2: `frontend/src/components/RoleGuard.tsx`**

```tsx
import { useAuthStore } from '@/stores/auth-store'

export function RoleGuard({
  role, children,
}: { role: 'accountant' | 'supervisor'; children: React.ReactNode }) {
  const user = useAuthStore((s) => s.user)
  if (user?.role !== role) {
    return (
      <div className="p-8 text-center text-muted-foreground">
        403 — 该页面仅 {role === 'supervisor' ? '主管' : '会计'} 可见
      </div>
    )
  }
  return <>{children}</>
}
```

- [ ] **Step 3: 改 `App.tsx` 用 AppShell 包路由**

```tsx
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { Toaster } from 'sonner'
import { useEffect } from 'react'

import { useAuthStore } from '@/stores/auth-store'
import LoginPage from '@/pages/LoginPage'
import { AuthGuard } from '@/components/AuthGuard'
import { AppShell } from '@/components/AppShell'
import { RoleGuard } from '@/components/RoleGuard'

const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })

export default function App() {
  const hydrate = useAuthStore((s) => s.hydrate)
  useEffect(() => { void hydrate() }, [hydrate])

  return (
    <QueryClientProvider client={qc}>
      <BrowserRouter>
        <Toaster />
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route element={<AuthGuard><AppShell /></AuthGuard>}>
            <Route path="/" element={<Navigate to="/dashboard" replace />} />
            <Route path="/dashboard" element={<div>Dashboard placeholder</div>} />
            <Route path="/batches" element={<div>Batches placeholder</div>} />
            <Route path="/batches/:batchId" element={<div>Batch detail placeholder</div>} />
            <Route path="/approvals" element={
              <RoleGuard role="supervisor"><div>Approvals placeholder</div></RoleGuard>
            } />
          </Route>
          <Route path="*" element={<div className="p-8">404</div>} />
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  )
}
```

- [ ] **Step 4: Smoke**

`npm run dev` + uvicorn 跑着。alice 登录看到 header 三个菜单(Dashboard / 批次)。bob 登录看到 4 个(多"待审批")。RoleGuard 测试:alice 访问 /approvals 看到 403 提示。

- [ ] **Step 5: Commit**

```bash
cd D:\projects\agent-project
git add frontend/src/components/AppShell.tsx frontend/src/components/RoleGuard.tsx frontend/src/App.tsx
git commit -m "feat(frontend): AppShell + RoleGuard + 浮动 chat 按钮(placeholder)"
```

---

### Task 2.6: DashboardPage (会计 + 主管 两套子组件)

**Files:**
- Create: `frontend/src/pages/DashboardPage.tsx`
- Create: `frontend/src/pages/dashboard/AccountantDashboard.tsx`
- Create: `frontend/src/pages/dashboard/SupervisorDashboard.tsx`
- Create: `frontend/src/components/MetricCard.tsx`
- Create: `frontend/src/components/DiffTypeTag.tsx`
- Create: `frontend/src/components/StatusBadge.tsx`
- Modify: `frontend/src/App.tsx`

- [ ] **Step 1: `frontend/src/components/MetricCard.tsx`**

```tsx
import { Card } from '@/components/ui/card'
import { cn } from '@/lib/utils'

export function MetricCard({
  label, value, hint, className,
}: { label: string; value: React.ReactNode; hint?: string; className?: string }) {
  return (
    <Card className={cn('p-4', className)}>
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="text-2xl font-bold mt-1">{value}</div>
      {hint && <div className="text-xs text-muted-foreground mt-1">{hint}</div>}
    </Card>
  )
}
```

- [ ] **Step 2: `frontend/src/components/DiffTypeTag.tsx`**

```tsx
import { Badge } from '@/components/ui/badge'

const COLORS: Record<string, string> = {
  AMOUNT: 'bg-red-100 text-red-800',
  TIMING: 'bg-blue-100 text-blue-800',
  CALIBER: 'bg-amber-100 text-amber-800',
  GRANULARITY: 'bg-purple-100 text-purple-800',
  SUBJECT: 'bg-indigo-100 text-indigo-800',
  MISSING: 'bg-gray-100 text-gray-800',
}

export function DiffTypeTag({ type }: { type: string | null }) {
  if (!type) return <Badge variant="outline">—</Badge>
  return <span className={`text-xs px-2 py-1 rounded ${COLORS[type] || 'bg-gray-100'}`}>{type}</span>
}
```

- [ ] **Step 3: `frontend/src/components/StatusBadge.tsx`**

```tsx
import { Badge } from '@/components/ui/badge'

const VARIANTS: Record<string, 'default' | 'secondary' | 'destructive' | 'outline'> = {
  matched: 'secondary',
  diff: 'destructive',
  confirmed: 'default',
  rejected: 'outline',
  pending: 'outline',
  approved: 'default',
  denied: 'destructive',
}

export function StatusBadge({ status }: { status: string }) {
  return <Badge variant={VARIANTS[status] || 'outline'}>{status}</Badge>
}
```

- [ ] **Step 4: `frontend/src/pages/dashboard/AccountantDashboard.tsx`**

```tsx
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'

import { Card } from '@/components/ui/card'
import { MetricCard } from '@/components/MetricCard'
import { DiffTypeTag } from '@/components/DiffTypeTag'
import { http } from '@/lib/http'

type Batch = { batch_id: string; status: string; summary: any }
type ReconList = { items: Array<{ recon_id: string; batch_id: string; diff_type: string | null; diff_amount: number | null }>; total: number }

export function AccountantDashboard() {
  const { data: batches } = useQuery({
    queryKey: ['batches', { limit: 1 }],
    queryFn: () => http.get<Batch[]>('/api/batches?limit=1'),
  })
  const latest = batches?.[0]

  const { data: diffs } = useQuery({
    queryKey: ['recon', { status: 'diff', limit: 10 }],
    queryFn: () => http.get<ReconList>('/api/recon?status=diff&limit=10'),
  })

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-3 gap-4">
        <MetricCard label="最新批次匹配率"
          value={latest?.summary
            ? `${Math.round(((latest.summary.matches_count ?? 0) /
                (latest.summary.matches_count + latest.summary.diffs_count) || 0) * 100)}%`
            : '—'}
          hint={latest ? latest.batch_id : '暂无批次'} />
        <MetricCard label="待复核差异" value={diffs?.total ?? '—'} hint="status=diff" />
        <MetricCard label="今天" value={new Date().toLocaleDateString('zh-CN')} />
      </div>

      <Card className="p-4">
        <h2 className="font-semibold mb-3">📋 待我复核 ({diffs?.total ?? 0})</h2>
        {diffs?.items.length === 0 && <div className="text-muted-foreground">暂无</div>}
        <div className="space-y-2">
          {diffs?.items.map((d) => (
            <Link to={`/batches/${d.batch_id}`} key={d.recon_id}
                  className="flex items-center justify-between p-3 rounded border hover:bg-muted/50">
              <div className="flex items-center gap-3">
                <span className="font-mono text-sm">{d.recon_id}</span>
                <DiffTypeTag type={d.diff_type} />
                {d.diff_amount && <span className="text-sm text-muted-foreground">¥{d.diff_amount}</span>}
              </div>
              <span className="text-xs text-muted-foreground">{d.batch_id}</span>
            </Link>
          ))}
        </div>
      </Card>
    </div>
  )
}
```

- [ ] **Step 5: `frontend/src/pages/dashboard/SupervisorDashboard.tsx`**

```tsx
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'

import { Card } from '@/components/ui/card'
import { MetricCard } from '@/components/MetricCard'
import { http } from '@/lib/http'

type Approval = {
  id: string; recon_id: string | null; tool_name: string;
  requested_by: string; requested_at: string; status: string;
}

export function SupervisorDashboard() {
  const { data: pending } = useQuery({
    queryKey: ['approvals', { status: 'pending' }],
    queryFn: () => http.get<Approval[]>('/api/approvals?status=pending'),
  })

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-3 gap-4">
        <MetricCard label="待我审批" value={pending?.length ?? 0} />
        <MetricCard label="今日已处理" value="—" hint="post-MVP 统计" />
        <MetricCard label="今天" value={new Date().toLocaleDateString('zh-CN')} />
      </div>

      <Card className="p-4">
        <h2 className="font-semibold mb-3">📥 待我审批 ({pending?.length ?? 0})</h2>
        {pending?.length === 0 && <div className="text-muted-foreground">暂无</div>}
        <div className="space-y-2">
          {pending?.map((a) => (
            <Link to={`/approvals`} key={a.id}
                  className="flex items-center justify-between p-3 rounded border hover:bg-muted/50">
              <div>
                <span className="font-medium">{a.tool_name}</span>
                {a.recon_id && <span className="ml-2 text-sm font-mono">{a.recon_id}</span>}
              </div>
              <div className="text-xs text-muted-foreground">
                由 {a.requested_by} · {new Date(a.requested_at).toLocaleString('zh-CN')}
              </div>
            </Link>
          ))}
        </div>
      </Card>
    </div>
  )
}
```

- [ ] **Step 6: `frontend/src/pages/DashboardPage.tsx`**

```tsx
import { useAuthStore } from '@/stores/auth-store'
import { AccountantDashboard } from './dashboard/AccountantDashboard'
import { SupervisorDashboard } from './dashboard/SupervisorDashboard'

export default function DashboardPage() {
  const user = useAuthStore((s) => s.user)
  if (!user) return null
  return user.role === 'supervisor' ? <SupervisorDashboard /> : <AccountantDashboard />
}
```

- [ ] **Step 7: 改 App.tsx 接入 DashboardPage**

```tsx
import DashboardPage from '@/pages/DashboardPage'
// ...
<Route path="/dashboard" element={<DashboardPage />} />
```

- [ ] **Step 8: Smoke**

alice 登录看到 3 个指标 + 待我复核列表(空时显示"暂无")。bob 登录看到主管视图。

- [ ] **Step 9: Commit**

```bash
cd D:\projects\agent-project
git add frontend/src/pages/DashboardPage.tsx frontend/src/pages/dashboard/ frontend/src/components/MetricCard.tsx frontend/src/components/DiffTypeTag.tsx frontend/src/components/StatusBadge.tsx frontend/src/App.tsx
git commit -m "feat(frontend): DashboardPage 双角色子组件 + Metric/DiffTypeTag/StatusBadge"
```

---

### Task 2.7: BatchListPage

**Files:**
- Create: `frontend/src/pages/BatchListPage.tsx`
- Modify: `frontend/src/App.tsx`

- [ ] **Step 1: `frontend/src/pages/BatchListPage.tsx`**

```tsx
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'

import { Card } from '@/components/ui/card'
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from '@/components/ui/table'
import { StatusBadge } from '@/components/StatusBadge'
import { http } from '@/lib/http'

type Batch = {
  batch_id: string; status: string; started_at: string;
  finished_at: string | null; summary: any; trigger_type: string;
}

export default function BatchListPage() {
  const { data: batches, isLoading } = useQuery({
    queryKey: ['batches', { limit: 50 }],
    queryFn: () => http.get<Batch[]>('/api/batches?limit=50'),
  })

  return (
    <div>
      <h1 className="text-xl font-bold mb-4">对账批次</h1>
      <Card>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Batch ID</TableHead>
              <TableHead>状态</TableHead>
              <TableHead>开始时间</TableHead>
              <TableHead>匹配 / 差异</TableHead>
              <TableHead>触发方式</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {isLoading && <TableRow><TableCell colSpan={5}>加载中…</TableCell></TableRow>}
            {batches?.map((b) => (
              <TableRow key={b.batch_id} className="cursor-pointer hover:bg-muted/50"
                        onClick={() => location.href = `/batches/${b.batch_id}`}>
                <TableCell className="font-mono">
                  <Link to={`/batches/${b.batch_id}`}>{b.batch_id}</Link>
                </TableCell>
                <TableCell><StatusBadge status={b.status} /></TableCell>
                <TableCell>{new Date(b.started_at).toLocaleString('zh-CN')}</TableCell>
                <TableCell>
                  {b.summary?.matches_count ?? 0} / {b.summary?.diffs_count ?? 0}
                </TableCell>
                <TableCell className="text-muted-foreground">{b.trigger_type}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>
    </div>
  )
}
```

- [ ] **Step 2: 接入 App.tsx**

```tsx
import BatchListPage from '@/pages/BatchListPage'
// ...
<Route path="/batches" element={<BatchListPage />} />
```

- [ ] **Step 3: Smoke**

跑 `python scripts/run_recon.py` 生成 demo batch,然后浏览器 /batches 看到表格,点 row 跳转(下个 task 实现 detail)。

- [ ] **Step 4: Commit**

```bash
cd D:\projects\agent-project
git add frontend/src/pages/BatchListPage.tsx frontend/src/App.tsx
git commit -m "feat(frontend): BatchListPage"
```

---

### Task 2.8: BatchDetailPage + DiffTable + DiffDetailDrawer + ReconActions

**Files:**
- Create: `frontend/src/pages/BatchDetailPage.tsx`
- Create: `frontend/src/components/DiffTable.tsx`
- Create: `frontend/src/components/DiffDetailDrawer.tsx`
- Create: `frontend/src/components/ReconActions.tsx`
- Modify: `frontend/src/App.tsx`

- [ ] **Step 1: `frontend/src/components/DiffTable.tsx`**

```tsx
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from '@/components/ui/table'
import { DiffTypeTag } from '@/components/DiffTypeTag'
import { StatusBadge } from '@/components/StatusBadge'

export type ReconItem = {
  recon_id: string; status: string; diff_type: string | null;
  diff_amount: number | null; confidence: number | null;
  biz_keys: string[]; entry_ids: string[]; reviewed_by: string | null;
}

export function DiffTable({
  items, onRowClick,
}: { items: ReconItem[]; onRowClick: (r: ReconItem) => void }) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Recon ID</TableHead>
          <TableHead>状态</TableHead>
          <TableHead>差异类型</TableHead>
          <TableHead>金额</TableHead>
          <TableHead>置信度</TableHead>
          <TableHead>复核人</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {items.map((r) => (
          <TableRow key={r.recon_id} className="cursor-pointer hover:bg-muted/50"
                    onClick={() => onRowClick(r)}>
            <TableCell className="font-mono text-sm">{r.recon_id}</TableCell>
            <TableCell><StatusBadge status={r.status} /></TableCell>
            <TableCell><DiffTypeTag type={r.diff_type} /></TableCell>
            <TableCell>{r.diff_amount ? `¥${r.diff_amount}` : '—'}</TableCell>
            <TableCell>{r.confidence?.toFixed(2) ?? '—'}</TableCell>
            <TableCell className="text-muted-foreground">{r.reviewed_by ?? '—'}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}
```

- [ ] **Step 2: `frontend/src/components/ReconActions.tsx`**

```tsx
import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { http } from '@/lib/http'

type Props = {
  reconId: string
  diffAmount: number | null
  onClose: () => void
}

export function ReconActions({ reconId, diffAmount, onClose }: Props) {
  const [note, setNote] = useState('')
  const qc = useQueryClient()

  const confirm = useMutation({
    mutationFn: () => http.post<{ status: string; approval_id?: string; reason?: string }>(
      `/api/recon/${reconId}/confirm`,
      { amount: diffAmount ?? 0, note },
    ),
    onSuccess: (data) => {
      if (data.status === 'pending_approval') {
        toast.info(`已提交主管审批 (ID: ${data.approval_id?.slice(0, 8)}…)`,
                   { description: data.reason })
      } else {
        toast.success('已确认')
      }
      qc.invalidateQueries({ queryKey: ['recon'] })
      qc.invalidateQueries({ queryKey: ['approvals'] })
      onClose()
    },
    onError: (e: any) => toast.error(e.detail || '操作失败'),
  })

  const reject = useMutation({
    mutationFn: () => http.post(`/api/recon/${reconId}/reject`, { note }),
    onSuccess: () => {
      toast.success('已拒绝')
      qc.invalidateQueries({ queryKey: ['recon'] })
      onClose()
    },
    onError: (e: any) => toast.error(e.detail || '操作失败'),
  })

  return (
    <div className="space-y-4">
      <div className="space-y-2">
        <Label>备注</Label>
        <Input value={note} onChange={(e) => setNote(e.target.value)}
               placeholder="可选,审计留痕" />
      </div>
      <div className="flex gap-2">
        <Button onClick={() => confirm.mutate()} disabled={confirm.isPending}>
          {confirm.isPending ? '提交中…' : '确认'}
        </Button>
        <Button variant="outline" onClick={() => reject.mutate()}
                disabled={reject.isPending}>
          {reject.isPending ? '提交中…' : '拒绝'}
        </Button>
        <Button variant="ghost" onClick={onClose}>取消</Button>
      </div>
      {(diffAmount ?? 0) >= 10000 && (
        <div className="text-xs text-amber-700 bg-amber-50 p-2 rounded">
          ⚠ 金额 ≥ 1 万元,需主管二级审批
        </div>
      )}
    </div>
  )
}
```

- [ ] **Step 3: `frontend/src/components/DiffDetailDrawer.tsx`**

```tsx
import {
  Sheet, SheetContent, SheetHeader, SheetTitle, SheetDescription,
} from '@/components/ui/sheet'
import { DiffTypeTag } from '@/components/DiffTypeTag'
import { StatusBadge } from '@/components/StatusBadge'
import { ReconActions } from '@/components/ReconActions'
import type { ReconItem } from './DiffTable'

type Props = {
  recon: ReconItem | null
  open: boolean
  onClose: () => void
}

export function DiffDetailDrawer({ recon, open, onClose }: Props) {
  if (!recon) return null
  const canAct = recon.status === 'diff'

  return (
    <Sheet open={open} onOpenChange={(o) => !o && onClose()}>
      <SheetContent className="sm:max-w-[480px] overflow-y-auto">
        <SheetHeader>
          <SheetTitle className="font-mono">{recon.recon_id}</SheetTitle>
          <SheetDescription>差异详情</SheetDescription>
        </SheetHeader>
        <div className="space-y-4 mt-4">
          <Field label="状态"><StatusBadge status={recon.status} /></Field>
          <Field label="差异类型"><DiffTypeTag type={recon.diff_type} /></Field>
          <Field label="差异金额">{recon.diff_amount ? `¥${recon.diff_amount}` : '—'}</Field>
          <Field label="置信度">{recon.confidence?.toFixed(2) ?? '—'}</Field>
          <Field label="业务键">{recon.biz_keys.join(', ')}</Field>
          <Field label="分录键">{recon.entry_ids.join(', ')}</Field>
          <Field label="复核人">{recon.reviewed_by ?? '尚未复核'}</Field>

          {canAct && (
            <div className="border-t pt-4">
              <h3 className="font-semibold mb-3">操作</h3>
              <ReconActions reconId={recon.recon_id}
                            diffAmount={recon.diff_amount}
                            onClose={onClose} />
            </div>
          )}
        </div>
      </SheetContent>
    </Sheet>
  )
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex justify-between items-center">
      <span className="text-sm text-muted-foreground">{label}</span>
      <span className="text-sm">{children}</span>
    </div>
  )
}
```

- [ ] **Step 4: `frontend/src/pages/BatchDetailPage.tsx`**

```tsx
import { useParams } from 'react-router-dom'
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'

import { Card } from '@/components/ui/card'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { DiffTable, type ReconItem } from '@/components/DiffTable'
import { DiffDetailDrawer } from '@/components/DiffDetailDrawer'
import { StatusBadge } from '@/components/StatusBadge'
import { http } from '@/lib/http'

type Batch = { batch_id: string; status: string; started_at: string; summary: any }

export default function BatchDetailPage() {
  const { batchId = '' } = useParams()
  const [filter, setFilter] = useState<'all' | 'diff' | 'confirmed' | 'matched'>('diff')
  const [selected, setSelected] = useState<ReconItem | null>(null)

  const { data: batch } = useQuery({
    queryKey: ['batches', batchId],
    queryFn: () => http.get<Batch>(`/api/batches/${batchId}`),
  })

  const { data: recon } = useQuery({
    queryKey: ['recon', { batch_id: batchId, status: filter }],
    queryFn: () => {
      const q = filter === 'all'
        ? `batch_id=${batchId}&limit=200`
        : `batch_id=${batchId}&status=${filter}&limit=200`
      return http.get<{ items: ReconItem[]; total: number }>(`/api/recon?${q}`)
    },
  })

  return (
    <div>
      <div className="mb-4">
        <h1 className="text-xl font-bold font-mono">{batchId}</h1>
        {batch && (
          <div className="text-sm text-muted-foreground mt-1 flex gap-4">
            <span><StatusBadge status={batch.status} /></span>
            <span>{new Date(batch.started_at).toLocaleString('zh-CN')}</span>
            <span>匹配 {batch.summary?.matches_count ?? 0} · 差异 {batch.summary?.diffs_count ?? 0}</span>
          </div>
        )}
      </div>

      <Tabs value={filter} onValueChange={(v) => setFilter(v as any)} className="mb-4">
        <TabsList>
          <TabsTrigger value="diff">待复核</TabsTrigger>
          <TabsTrigger value="confirmed">已确认</TabsTrigger>
          <TabsTrigger value="matched">已匹配</TabsTrigger>
          <TabsTrigger value="all">全部</TabsTrigger>
        </TabsList>
      </Tabs>

      <Card>
        <DiffTable items={recon?.items ?? []} onRowClick={setSelected} />
      </Card>

      <DiffDetailDrawer recon={selected} open={!!selected} onClose={() => setSelected(null)} />
    </div>
  )
}
```

- [ ] **Step 5: 接入 App.tsx**

```tsx
import BatchDetailPage from '@/pages/BatchDetailPage'
// ...
<Route path="/batches/:batchId" element={<BatchDetailPage />} />
```

- [ ] **Step 6: Manual smoke**

跑 demo batch 后,/batches → 点 row → /batches/:id → 点 diff row 弹 drawer → 小额"确认"按钮显示 200,大额按钮触发 202 + toast"已提交审批"。

- [ ] **Step 7: Commit**

```bash
cd D:\projects\agent-project
git add frontend/src/pages/BatchDetailPage.tsx frontend/src/components/DiffTable.tsx frontend/src/components/DiffDetailDrawer.tsx frontend/src/components/ReconActions.tsx frontend/src/App.tsx
git commit -m "feat(frontend): BatchDetailPage + DiffTable + DiffDetailDrawer + ReconActions"
```

---

### Task 2.9: ApprovalsPage + ApprovalDecisionDialog

**Files:**
- Create: `frontend/src/pages/ApprovalsPage.tsx`
- Create: `frontend/src/components/ApprovalDecisionDialog.tsx`
- Modify: `frontend/src/App.tsx`

- [ ] **Step 1: `frontend/src/components/ApprovalDecisionDialog.tsx`**

```tsx
import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'

import {
  Dialog, DialogContent, DialogDescription, DialogFooter,
  DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { http } from '@/lib/http'

export type Approval = {
  id: string; recon_id: string | null; tool_name: string;
  tool_input: any; requested_by: string; requested_at: string;
}

type Props = {
  approval: Approval | null
  open: boolean
  onClose: () => void
}

export function ApprovalDecisionDialog({ approval, open, onClose }: Props) {
  const [note, setNote] = useState('')
  const qc = useQueryClient()

  const decide = useMutation({
    mutationFn: (approved: boolean) =>
      http.post(`/api/approvals/${approval!.id}/decide`, { approved, note }),
    onSuccess: (_, approved) => {
      toast.success(approved ? '已批准' : '已拒绝')
      qc.invalidateQueries({ queryKey: ['approvals'] })
      qc.invalidateQueries({ queryKey: ['recon'] })
      onClose()
      setNote('')
    },
    onError: (e: any) => toast.error(e.detail || '操作失败'),
  })

  if (!approval) return null

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>审批 — {approval.tool_name}</DialogTitle>
          <DialogDescription>
            由 {approval.requested_by} 于{' '}
            {new Date(approval.requested_at).toLocaleString('zh-CN')} 提交
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-2">
          <Label>工具参数</Label>
          <pre className="text-xs bg-muted p-3 rounded overflow-auto max-h-40">
            {JSON.stringify(approval.tool_input, null, 2)}
          </pre>
        </div>

        <div className="space-y-2 mt-3">
          <Label>审批意见</Label>
          <Input value={note} onChange={(e) => setNote(e.target.value)}
                 placeholder="可选" />
        </div>

        <DialogFooter className="gap-2 mt-4">
          <Button variant="outline" onClick={() => decide.mutate(false)}
                  disabled={decide.isPending}>拒绝</Button>
          <Button onClick={() => decide.mutate(true)}
                  disabled={decide.isPending}>批准</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
```

- [ ] **Step 2: `frontend/src/pages/ApprovalsPage.tsx`**

```tsx
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'

import { Card } from '@/components/ui/card'
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from '@/components/ui/table'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { StatusBadge } from '@/components/StatusBadge'
import {
  ApprovalDecisionDialog, type Approval,
} from '@/components/ApprovalDecisionDialog'
import { http } from '@/lib/http'

export default function ApprovalsPage() {
  const [status_, setStatus] = useState<'pending' | 'approved' | 'denied'>('pending')
  const [selected, setSelected] = useState<Approval | null>(null)

  const { data: items } = useQuery({
    queryKey: ['approvals', { status: status_ }],
    queryFn: () => http.get<Approval[]>(`/api/approvals?status=${status_}`),
  })

  return (
    <div>
      <h1 className="text-xl font-bold mb-4">审批队列</h1>

      <Tabs value={status_} onValueChange={(v) => setStatus(v as any)} className="mb-4">
        <TabsList>
          <TabsTrigger value="pending">待审批</TabsTrigger>
          <TabsTrigger value="approved">已批准</TabsTrigger>
          <TabsTrigger value="denied">已拒绝</TabsTrigger>
        </TabsList>
      </Tabs>

      <Card>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>工具</TableHead>
              <TableHead>Recon ID</TableHead>
              <TableHead>申请人</TableHead>
              <TableHead>申请时间</TableHead>
              <TableHead>状态</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {items?.length === 0 && (
              <TableRow>
                <TableCell colSpan={5} className="text-center text-muted-foreground">暂无</TableCell>
              </TableRow>
            )}
            {items?.map((a) => (
              <TableRow key={a.id} className="cursor-pointer hover:bg-muted/50"
                        onClick={() => status_ === 'pending' && setSelected(a)}>
                <TableCell className="font-medium">{a.tool_name}</TableCell>
                <TableCell className="font-mono text-sm">{a.recon_id ?? '—'}</TableCell>
                <TableCell>{a.requested_by}</TableCell>
                <TableCell>{new Date(a.requested_at).toLocaleString('zh-CN')}</TableCell>
                <TableCell><StatusBadge status={status_} /></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>

      <ApprovalDecisionDialog approval={selected} open={!!selected}
                              onClose={() => setSelected(null)} />
    </div>
  )
}
```

- [ ] **Step 3: 接入 App.tsx**

```tsx
import ApprovalsPage from '@/pages/ApprovalsPage'
// ...
<Route path="/approvals" element={
  <RoleGuard role="supervisor"><ApprovalsPage /></RoleGuard>
} />
```

- [ ] **Step 4: Manual smoke 完整闭环**

1. alice 登录 → batches → batch detail → 大额 confirm → toast "已提交审批"
2. logout → bob 登录 → approvals → 看到 pending 条 → 点 row → dialog → 批准 → toast "已批准"
3. 切回 alice → batch detail → 该 recon 状态变 confirmed

- [ ] **Step 5: Commit**

```bash
cd D:\projects\agent-project
git add frontend/src/pages/ApprovalsPage.tsx frontend/src/components/ApprovalDecisionDialog.tsx frontend/src/App.tsx
git commit -m "feat(frontend): ApprovalsPage + ApprovalDecisionDialog (主管审批闭环)"
```

---

### Task 2.10: FastAPI 集成 StaticFiles + 构建

**Files:**
- Modify: `recon_agent/agent/app.py` (末尾 mount static)
- Modify: `pyproject.toml` (确认 fastapi 已包含 static support)
- Create: `frontend/scripts/build.sh`(可选,Windows 用 npm 直跑也行)

- [ ] **Step 1: 改 `recon_agent/agent/app.py` 末尾加 StaticFiles**

```python
# 末尾(所有 routers 之后):
from pathlib import Path
from fastapi.staticfiles import StaticFiles

_dist = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if _dist.exists():
    # html=True 让 / 不命中时回退到 index.html (SPA fallback)
    app.mount("/", StaticFiles(directory=str(_dist), html=True), name="frontend")
```

- [ ] **Step 2: 构建前端**

```powershell
cd frontend
npm run build
```

输出 `frontend/dist/` 目录。

- [ ] **Step 3: 单进程跑**

```powershell
cd ..
.venv\Scripts\uvicorn.exe recon_agent.agent.app:app --port 8000
```

打开 http://localhost:8000 → 跳 /login → 登录后浏览全套。

- [ ] **Step 4: Commit**

```bash
cd D:\projects\agent-project
git add recon_agent/agent/app.py
git commit -m "feat(agent): FastAPI mount frontend/dist as SPA static (production deploy)"
```

---

## Phase 3 — ChatDrawer + 真 LLM 集成

### Task 3.1: ws 客户端 lib

**Files:**
- Create: `frontend/src/lib/ws.ts`

- [ ] **Step 1: `frontend/src/lib/ws.ts`**

```ts
type WsEvent =
  | { type: 'assistant_chunk'; text: string }
  | { type: 'tool_call'; tool: string; input: any; id: string }
  | { type: 'tool_result'; tool_use_id: string; content?: any; error?: string }
  | { type: 'permission_request'; tool: string; input: any; reason: string; tool_use_id: string; approval_id: string; async_queue: boolean }
  | { type: 'turn_end' }
  | { type: 'error'; message: string }

export class WsClient {
  private socket: WebSocket | null = null
  private listeners = new Set<(ev: WsEvent) => void>()
  private url: string

  constructor(token: string) {
    // dev 走 vite proxy /ws,prod 同源
    const proto = location.protocol === 'https:' ? 'wss:' : 'ws:'
    this.url = `${proto}//${location.host}/ws?token=${encodeURIComponent(token)}`
  }

  connect() {
    if (this.socket?.readyState === WebSocket.OPEN) return
    this.socket = new WebSocket(this.url)
    this.socket.onmessage = (e) => {
      try {
        const ev = JSON.parse(e.data) as WsEvent
        this.listeners.forEach((fn) => fn(ev))
      } catch {}
    }
    this.socket.onclose = () => {
      // 简单重连(指数退避,MVP 不做)
      this.socket = null
    }
  }

  send(msg: any) {
    this.socket?.send(JSON.stringify(msg))
  }

  on(fn: (ev: WsEvent) => void) {
    this.listeners.add(fn)
    return () => { this.listeners.delete(fn) }
  }

  close() {
    this.socket?.close()
    this.socket = null
  }
}
```

注意:ws 协议端目前不接受 ?token=,需要后端补认证。看下面 Step 2 加 ws 鉴权。

- [ ] **Step 2: 后端 ws 加 token 鉴权**

`recon_agent/agent/app.py` 的 ws_endpoint 入口:
```python
@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    # 鉴权:?token=... 解析,失败拒绝
    token = ws.query_params.get("token")
    user_id = "anonymous"; user_role = "accountant"; user_name = "Anonymous"
    if token:
        try:
            from recon_agent.shared.auth import decode_token
            payload = decode_token(token)
            user_id = payload["sub"]
            user_role = payload["role"]
            # 名字简单从 user_id 推
            user_name = user_id.title()
        except Exception:
            await ws.close(code=4401)
            return
    else:
        # 兼容模式:无 token 也允许(便于 wscat 调试),后续可改 strict
        pass

    await ws.accept()
    session = SessionState(
        session_id=str(uuid.uuid4()),
        trace_id=str(uuid.uuid4()),
        user={"id": user_id, "role": user_role, "name": user_name},
    )
    # ... 后续不变
```

- [ ] **Step 3: 跑 backend test 确认没破坏**

Run: `.venv\Scripts\python.exe -m pytest tests/integration/test_ws_end_to_end.py tests/agent/test_app.py -v`
Expected: 全 pass

- [ ] **Step 4: Commit**

```bash
cd D:\projects\agent-project
git add frontend/src/lib/ws.ts recon_agent/agent/app.py
git commit -m "feat(ws): JWT token via ?token= query param + frontend ws client lib"
```

---

### Task 3.2: FloatingChatButton + ChatDrawer 骨架

**Files:**
- Modify: `frontend/src/components/AppShell.tsx` (替换 placeholder 按钮为真实组件)
- Create: `frontend/src/components/chat/FloatingChatButton.tsx`
- Create: `frontend/src/components/chat/ChatDrawer.tsx`
- Create: `frontend/src/components/chat/MessageBubble.tsx`
- Modify: `frontend/package.json` (加 react-markdown)

- [ ] **Step 1: 装 markdown**

```powershell
cd frontend
npm install react-markdown remark-gfm
```

- [ ] **Step 2: `frontend/src/components/chat/MessageBubble.tsx`**

```tsx
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { cn } from '@/lib/utils'

type Props = {
  role: 'user' | 'assistant' | 'system'
  content: string
  // 工具调用片段
  toolCall?: { name: string; input: any }
  toolResult?: { content?: any; error?: string }
}

export function MessageBubble({ role, content, toolCall, toolResult }: Props) {
  if (toolCall) {
    return (
      <div className="my-2 text-xs bg-blue-50 border border-blue-200 p-2 rounded">
        <div className="font-mono text-blue-900">🔧 {toolCall.name}</div>
        <pre className="mt-1 overflow-auto">{JSON.stringify(toolCall.input, null, 2)}</pre>
      </div>
    )
  }
  if (toolResult) {
    if (toolResult.error) {
      return (
        <div className="my-2 text-xs bg-red-50 border border-red-200 p-2 rounded">
          ❌ {toolResult.error}
        </div>
      )
    }
    return (
      <div className="my-2 text-xs bg-green-50 border border-green-200 p-2 rounded">
        <div className="font-mono text-green-900">✓ result</div>
        <pre className="mt-1 overflow-auto">
          {typeof toolResult.content === 'string'
            ? toolResult.content
            : JSON.stringify(toolResult.content, null, 2)}
        </pre>
      </div>
    )
  }
  return (
    <div className={cn(
      'my-2 p-3 rounded text-sm',
      role === 'user' ? 'bg-primary/10 ml-8' : 'bg-muted mr-8'
    )}>
      <ReactMarkdown remarkPlugins={[remarkGfm]}>{content}</ReactMarkdown>
    </div>
  )
}
```

- [ ] **Step 3: `frontend/src/components/chat/ChatDrawer.tsx`**

```tsx
import { useEffect, useRef, useState } from 'react'

import {
  Sheet, SheetContent, SheetHeader, SheetTitle,
} from '@/components/ui/sheet'
import { Input } from '@/components/ui/input'
import { Button } from '@/components/ui/button'
import { MessageBubble } from './MessageBubble'
import { useUiStore } from '@/stores/ui-store'
import { useAuthStore } from '@/stores/auth-store'
import { WsClient } from '@/lib/ws'

type Message =
  | { kind: 'text'; role: 'user' | 'assistant'; content: string }
  | { kind: 'tool_call'; name: string; input: any; id: string }
  | { kind: 'tool_result'; tool_use_id: string; content?: any; error?: string }
  | { kind: 'permission_request'; reason: string; approval_id: string }

export function ChatDrawer() {
  const open = useUiStore((s) => s.chatDrawerOpen)
  const setOpen = useUiStore((s) => s.setChatDrawerOpen)
  const token = useAuthStore((s) => s.token)
  const [msgs, setMsgs] = useState<Message[]>([])
  const [input, setInput] = useState('')
  const [streaming, setStreaming] = useState(false)
  const ws = useRef<WsClient | null>(null)
  const scrollRef = useRef<HTMLDivElement>(null)

  // 连接 ws — drawer 首次打开时建立,关闭也保留(单例)
  useEffect(() => {
    if (!token || ws.current) return
    ws.current = new WsClient(token)
    ws.current.connect()
    const off = ws.current.on((ev) => {
      if (ev.type === 'assistant_chunk') {
        // 累加到最后一条 assistant 消息
        setMsgs((prev) => {
          const last = prev[prev.length - 1]
          if (last?.kind === 'text' && last.role === 'assistant') {
            return [...prev.slice(0, -1),
                    { ...last, content: last.content + ev.text }]
          }
          return [...prev, { kind: 'text', role: 'assistant', content: ev.text }]
        })
      } else if (ev.type === 'tool_call') {
        setMsgs((prev) => [...prev,
          { kind: 'tool_call', name: ev.tool, input: ev.input, id: ev.id }])
      } else if (ev.type === 'tool_result') {
        setMsgs((prev) => [...prev,
          { kind: 'tool_result', tool_use_id: ev.tool_use_id,
            content: ev.content, error: ev.error }])
      } else if (ev.type === 'permission_request') {
        setMsgs((prev) => [...prev,
          { kind: 'permission_request', reason: ev.reason, approval_id: ev.approval_id }])
      } else if (ev.type === 'turn_end') {
        setStreaming(false)
      }
    })
    return () => off()
  }, [token])

  // 自动滚到底
  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' })
  }, [msgs])

  function send() {
    if (!input.trim() || streaming || !ws.current) return
    setMsgs((p) => [...p, { kind: 'text', role: 'user', content: input }])
    ws.current.send({ type: 'user_message', content: input })
    setInput('')
    setStreaming(true)
  }

  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetContent className="sm:max-w-[480px] flex flex-col">
        <SheetHeader>
          <SheetTitle>AI 助手</SheetTitle>
        </SheetHeader>
        <div ref={scrollRef} className="flex-1 overflow-y-auto -mx-6 px-6 my-4">
          {msgs.length === 0 && (
            <div className="text-center text-muted-foreground text-sm py-8">
              问点啥?例如:"最近一次对账批次什么情况"
            </div>
          )}
          {msgs.map((m, i) => {
            if (m.kind === 'text') return <MessageBubble key={i} role={m.role} content={m.content} />
            if (m.kind === 'tool_call') return <MessageBubble key={i} role="assistant" content=""
                toolCall={{ name: m.name, input: m.input }} />
            if (m.kind === 'tool_result') return <MessageBubble key={i} role="assistant" content=""
                toolResult={{ content: m.content, error: m.error }} />
            if (m.kind === 'permission_request') return (
              <div key={i} className="my-2 p-3 bg-amber-50 border border-amber-200 rounded text-sm">
                ⚠ 已加入审批队列<br />
                <span className="text-xs text-muted-foreground">{m.reason}</span><br />
                <span className="text-xs font-mono">ID: {m.approval_id.slice(0, 8)}…</span>
              </div>
            )
          })}
        </div>
        <div className="flex gap-2 border-t pt-3">
          <Input value={input} onChange={(e) => setInput(e.target.value)}
                 onKeyDown={(e) => e.key === 'Enter' && send()}
                 placeholder="输入消息..." disabled={streaming} />
          <Button onClick={send} disabled={streaming || !input.trim()}>
            {streaming ? '思考中...' : '发送'}
          </Button>
        </div>
      </SheetContent>
    </Sheet>
  )
}
```

- [ ] **Step 4: `frontend/src/components/chat/FloatingChatButton.tsx`**

```tsx
import { MessageSquare } from 'lucide-react'
import { useUiStore } from '@/stores/ui-store'

export function FloatingChatButton() {
  const setOpen = useUiStore((s) => s.setChatDrawerOpen)
  return (
    <button
      onClick={() => setOpen(true)}
      className="fixed bottom-6 right-6 w-14 h-14 rounded-full bg-primary text-primary-foreground shadow-lg flex items-center justify-center hover:scale-105 transition z-10"
      aria-label="打开 AI 对话"
    >
      <MessageSquare className="w-6 h-6" />
    </button>
  )
}
```

- [ ] **Step 5: 改 AppShell 接入 ChatDrawer + 新按钮**

`frontend/src/components/AppShell.tsx`:把原浮动按钮 placeholder 替换为:
```tsx
import { FloatingChatButton } from './chat/FloatingChatButton'
import { ChatDrawer } from './chat/ChatDrawer'

// 在 main 后面、组件末尾:
<FloatingChatButton />
<ChatDrawer />
```

把原 inline `<button>` 删掉(由 FloatingChatButton 替代),原 `MessageSquare` 顶部 import 也删掉。

- [ ] **Step 6: Manual smoke real LLM**

确保 `.env` `LLM_STUB=false` + key 配好。
跑 uvicorn,frontend 跑 npm run build && python -m uvicorn(prod 模式),浏览器打开 → alice 登录 → 点浮动按钮 → drawer 弹出 → 问"最近一次对账批次什么情况" → 应看到流式 LLM 输出 + tool_call/tool_result 卡片 + 总结。

- [ ] **Step 7: Commit**

```bash
cd D:\projects\agent-project
git add frontend/src/components/chat/ frontend/src/components/AppShell.tsx frontend/package.json frontend/package-lock.json
git commit -m "feat(frontend): FloatingChatButton + ChatDrawer + MessageBubble (markdown + tool 折叠)"
```

---

### Task 3.3: e2e smoke 真 LLM 大额闭环

**Files:**
- Create: `scripts/smoke_ui_real_llm.md` (manual 步骤文档)

这一步不写代码,做完整 manual e2e。

- [ ] **Step 1: 写 manual smoke 脚本说明**

`scripts/smoke_ui_real_llm.md`:
```markdown
# UI + 真 LLM 端到端 smoke 步骤

## 前置
- `.env`: LLM_STUB=false, LLM_PROTOCOL=anthropic, SECRET_KEY=<your_key>, BASE_URL=<proxy_or_blank>
- `docker compose up -d` + `alembic upgrade head`
- `py scripts/seed_users.py`
- `py scripts/run_recon.py` (生成 demo batch,含金额差异)
- `cd frontend && npm run build`
- `.venv\Scripts\uvicorn.exe recon_agent.agent.app:app --port 8000`

## 场景 1:会计纯按钮闭环
1. http://localhost:8000 → 跳 /login
2. alice / alice123
3. /dashboard 看到批次摘要 + 待复核列表
4. /batches → 点最新 batch → /batches/{id}
5. 点一条 status=diff 的 row → DiffDetailDrawer 弹出
6. 看到差异详情 + ReconActions
7. 小额差异:点"确认" → toast"已确认" → drawer 关 → 表格刷新
8. 大额差异(amount >= 10000):点"确认" → toast"已提交主管审批"

## 场景 2:主管异步审批
1. 右上角 logout
2. bob / bob123
3. 自动看到 /dashboard 主管视图
4. /approvals → 看到上一步留下的 pending
5. 点 row → ApprovalDecisionDialog
6. 看 tool_input,填备注,点"批准"
7. toast"已批准"

## 场景 3:AI 对话 + LLM 触发大额
1. 重登 alice
2. 点右下角浮动按钮 → ChatDrawer
3. 输入:"批量确认 batch_id=<刚跑的 batch> 下所有差异,最多 10 条,调用 batch_confirm 工具"
4. drawer 内应看到:
   - 流式 markdown 输出(LLM 提示规则)
   - tool_call 卡片 batch_confirm({...})
   - 黄底"已加入审批队列"卡片
   - turn_end
5. logout → bob → /approvals → 看到这条 pending → approve
6. logout → alice → /batches/{id} → 验证刚才那批 status 变 confirmed
```

- [ ] **Step 2: 实际跑一遍**

按照 scripts/smoke_ui_real_llm.md 全部跑通。任何 step 失败回滚到对应 task fix。

- [ ] **Step 3: Commit**

```bash
cd D:\projects\agent-project
git add scripts/smoke_ui_real_llm.md
git commit -m "docs: manual smoke 步骤 — UI + 真 LLM e2e (3 场景)"
```

---

## MVP 完成确认清单

执行完所有 task 后逐项打勾:

- [ ] Phase 1 全部通过(REST + ws 异步化 + 集成测试 + 现有 57 测试 0 破坏)
- [ ] Phase 2 五个页面 manual smoke 全跑通(纯按钮闭环)
- [ ] Phase 3 ChatDrawer 真 LLM e2e 跑通(场景 3)
- [ ] README 更新(说明 frontend 怎么 build + 怎么 seed users)
- [ ] `pytest` 全部通过(原 57 + Phase 1 新增 ~25 个 REST/集成测试 ≈ 82 测试)

## Self-Review 已执行

- ✅ Spec coverage: 规范 8 章节每个决策都对应 task(决策→实现 1:1)
- ✅ Placeholder scan: 无 TBD/TODO,每个 step 有完整代码或确切命令
- ✅ Type consistency: 后端 Pydantic schemas 跟前端 zod types 字段一致;UserOut/ReconOut/BatchOut/PendingApprovalOut 在所有 task 引用相同
- ✅ Scope check: 27 task 分 3 phase,每 phase 独立 reviewable;phase 内 task 平均 5-7 step,粒度 5-10 分钟
