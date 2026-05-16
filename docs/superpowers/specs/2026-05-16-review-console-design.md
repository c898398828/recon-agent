# 复核台 (Review Console) 设计文档

**日期**: 2026-05-16
**状态**: 设计完成,等待 writing-plans
**前置**: PRD F5.2、recon-agent MVP (Phase 0~6) 已完成、commit `7fee39f` 修复了 ws 权限闭环死锁

---

## 1. 目标与背景

MVP 完成后,9 个对话工具 + ws 协议 + 真 LLM 端到端都已跑通,但**没有可视界面** — 业务用户(会计、主管)无法通过浏览器看 batch、看差异、操作复核、走主管二级审批。

本设计交付**Tier 1 复核台 Web UI**,把已实现的能力包装成业务可用产品,完整覆盖 PRD F5.2 主管审批闭环。

不在本期: 移动端、I18N、暗色模式、多租户、真实 IdP 接入、Playwright 自动化。

---

## 2. 决策清单 (brainstorming 结论)

| # | 决策 | 选项 |
|---|---|---|
| 1 | 用户角色 | 会计 + 主管 双角色 |
| 2 | 首页布局 | 混合: 顶部指标卡 + 下方待办列表 |
| 3 | AI 对话集成 | 右下角浮动按钮 + Drawer(AI 是辅助,主区域 100% 数据) |
| 4 | 后端接口 | REST(按钮操作) + WebSocket(AI 对话) 双协议 |
| 5 | 审批工作流 | 异步队列(pending_approvals 表),主管不必在线 |
| 6 | 前端技术栈 | React 18 + shadcn/ui + Tailwind + Vite + TS |
| 7 | 认证 | JWT 本地签发(HS256) + users 表 + bcrypt(seed alice/bob) |
| 8 | 仓库结构 | monorepo: `frontend/` 平级目录,FastAPI 代接 `frontend/dist` 静态资源 |

---

## 3. 系统架构

```
┌─────────────────────────────────────────────────────────┐
│  Browser   (alice 会计 | bob 主管)                       │
│  ┌───────────────────────────────────────────────────┐  │
│  │  React SPA  (Vite build → frontend/dist/)         │  │
│  │  ├─ Router: /login /dashboard /batches            │  │
│  │  │          /batches/:id /approvals               │  │
│  │  ├─ State: zustand (auth + ui)                    │  │
│  │  ├─ HTTP: tanstack-query + JWT auto-attach        │  │
│  │  └─ FloatingChatButton ──► ChatDrawer (ws client) │  │
│  └───────────────────────────────────────────────────┘  │
└──────────┬────────────────────────────┬─────────────────┘
       REST (JWT)                  WS (?token=…)
           ▼                            ▼
┌─────────────────────────────────────────────────────────┐
│  FastAPI (uvicorn,单进程)                                │
│   /api/auth/{login,me}                                   │
│   /api/batches                  list / detail            │
│   /api/recon                    list / detail / confirm  │
│                                 reject                   │
│   /api/approvals                pending / decide         │
│   /ws                           现有 chat ws (异步化改造) │
│   /                             StaticFiles(dist/)       │
│   middleware: JWT verify(HS256) + 复用 PermissionEngine  │
│                                  + 复用 9 个 Tool 实现    │
└──────────┬──────────────────────────────────────────────┘
           │ async SQLAlchemy
           ▼
┌─────────────────────────────────────────────────────────┐
│  PostgreSQL                                              │
│   现有 7 表 + 新增 2 表:                                  │
│     • users (id, name, role, password_hash, ...)        │
│     • pending_approvals                                  │
│         (id, recon_id, tool_name, tool_input,           │
│          requested_by, status, reviewed_by, ...)        │
└─────────────────────────────────────────────────────────┘
```

### 6 条核心数据流

1. **登录**: UI → `POST /api/auth/login {username, password}` → 后端 bcrypt 校验 → 签 JWT (HS256, 8h TTL) → 存 localStorage
2. **看 Dashboard**: 进入后并发 `GET /api/batches?limit=10` + `GET /api/recon?status=diff&assignee=me`
3. **小额确认 (< 1 万)**: UI → `POST /api/recon/{id}/confirm` → PermissionEngine 判 allow → 同步调 `ConfirmDiffTool` → 200 + 结果
4. **大额确认 (≥ 1 万)**: UI → `POST /api/recon/{id}/confirm` → PermissionEngine 判 ask → 写 `pending_approvals (status=pending)` → 202 + approval_id
5. **主管审批**: UI → `GET /api/approvals?status=pending` → `POST /api/approvals/{id}/decide {approved, note}` → 后端回放原工具 + 更新 `pending_approvals`
6. **AI 对话**: UI → ws connect (`?token=…`) → 现有 `query_loop` 不动 → ChatDrawer 流式渲染

### ws 内 LLM 触发大额操作 — 异步化改造

`ask_user` 旧行为是写 future 阻塞等 ws response (5 min timeout)。新行为统一走 pending_approvals:

```
旧: query_loop → ask_user → ws.send(permission_request) → await future(300s)
新: query_loop → ask_user → 写 pending_approvals(pending)
                          → ws.send(permission_request)        ← 仅作通知
                          → return False                       ← 立即返回
                          → 工具本轮不执行 → LLM 总结"已加入审批队列"
```

主管之后异步 approve,后端独立调原工具。MVP 不做"主管批准后主动通知会计 ws"(post-MVP)。

`ws_endpoint` 的 background task 并发结构 (commit 7fee39f) **保留** — 即使 ask_user 不再阻塞,该结构对未来扩展(如反向推送审批通知)仍是基础。

---

## 4. 数据模型与 REST 契约

### 4.1 新增 2 张表

#### users 表

```sql
CREATE TABLE users (
  id            VARCHAR(50) PRIMARY KEY,       -- 'alice'、'bob'(与现有 reviewed_by 字段一致)
  name          VARCHAR(100) NOT NULL,         -- 显示名
  role          VARCHAR(20)  NOT NULL,         -- 'accountant' | 'supervisor'
  password_hash VARCHAR(255) NOT NULL,         -- bcrypt $2b$...
  active        BOOLEAN DEFAULT true,
  created_at    TIMESTAMPTZ DEFAULT now(),
  CHECK (role IN ('accountant', 'supervisor'))
);
```

Seed: `alice / alice123` (accountant), `bob / bob123` (supervisor)。密码经 bcrypt cost=12 哈希。

**id = username 字符串**: 现有 `recon_result.reviewed_by` 已经是字符串 `"alice"`,采用 username PK 让兼容性零摩擦,无需 backfill。

#### pending_approvals 表

```sql
CREATE TABLE pending_approvals (
  id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  recon_id        VARCHAR REFERENCES recon_result(recon_id),  -- 可空 (batch_confirm 时 NULL)
  tool_name       VARCHAR(50) NOT NULL,        -- 'confirm_diff'/'batch_confirm'/'trigger_rerun'
  tool_input      JSONB NOT NULL,              -- 主管批准时回放
  requested_by    VARCHAR(50) REFERENCES users(id) NOT NULL,
  requested_at    TIMESTAMPTZ DEFAULT now(),
  status          VARCHAR(20) DEFAULT 'pending',
  reviewed_by     VARCHAR(50) REFERENCES users(id),
  reviewed_at     TIMESTAMPTZ,
  decision_note   TEXT,
  trace_id        VARCHAR NOT NULL,
  CHECK (status IN ('pending', 'approved', 'denied'))
);
CREATE INDEX idx_pa_status_time   ON pending_approvals(status, requested_at);
CREATE INDEX idx_pa_requested_by  ON pending_approvals(requested_by);
CREATE INDEX idx_pa_recon_id      ON pending_approvals(recon_id);
```

`trace_id` 沿用提交时的 trace_id,主管批准时执行的工具 audit 仍归入同一 trace,审计链不断。

**trace_id 来源**:
- REST 路径 — 每个 `POST /api/recon/.../confirm` 请求在 handler 入口生成 `uuid4()`,记入 `pending_approvals.trace_id`
- ws 路径 — 沿用 `ws_endpoint` 启动时为该 session 生成的 `trace_id` (现有 SessionState 字段)
- 主管 `decide` 时 — 从 `pending_approvals.trace_id` 读取,传给 `build_session(supervisor, trace_id=pa.trace_id)`,确保"提交 → 审计 → 批准 → 执行 → 审计"五个事件在同一 trace 下

### 4.2 REST API 端点 (7 个)

| Method | Path | 角色 | 输入 | 输出 |
|---|---|---|---|---|
| POST | `/api/auth/login` | 公开 | `{username, password}` | `{token, user: {id, name, role}}` |
| GET | `/api/auth/me` | 已登录 | JWT | `{id, name, role}` |
| GET | `/api/batches?limit=N` | 已登录 | - | `[{batch_id, status, started_at, finished_at, summary}]` |
| GET | `/api/recon?status=&type=&assignee=&limit=&offset=` | 已登录 | - | `{items, total}` |
| POST | `/api/recon/{id}/confirm` | accountant | `{amount, note?}` | 200 `{status:"executed", result}` 或 202 `{status:"pending_approval", approval_id}` |
| POST | `/api/recon/{id}/reject` | accountant | `{note?}` | 200 `{status:"rejected"}` |
| GET | `/api/approvals?status=pending` | supervisor | - | `[{id, recon_id, tool_name, tool_input, requested_by, requested_at, status}]` |
| POST | `/api/approvals/{id}/decide` | supervisor | `{approved, note?}` | 200 `{status, result?}` |

### 4.3 关键执行逻辑

#### `POST /api/recon/{id}/confirm` (会计端按钮)

```python
async def confirm(recon_id, body, user, perm_engine, registry, session):
    tool_input = {"recon_id": recon_id, "amount": body.amount, "note": body.note}
    perm = perm_engine.check("confirm_diff", tool_input, user.model_dump())

    if perm.is_deny:
        raise HTTPException(403, perm.reason)

    if perm.is_ask:
        pa = PendingApproval(
            recon_id=recon_id, tool_name="confirm_diff",
            tool_input=tool_input, requested_by=user.id,
            trace_id=user.trace_id, status="pending",
        )
        session.add(pa); await session.commit()
        return JSONResponse(
            status_code=202,
            content={"status": "pending_approval",
                     "approval_id": str(pa.id),
                     "reason": perm.reason},
        )

    tool = registry.find("confirm_diff")
    result = await tool.call(tool_input, build_session(user))
    return {"status": "executed", "result": result}
```

#### `POST /api/approvals/{id}/decide` (主管端)

```python
async def decide(approval_id, body, supervisor, registry, session):
    if supervisor.role != "supervisor":
        raise HTTPException(403, "需主管角色")

    pa = await session.get(PendingApproval, approval_id)
    if pa is None:
        raise HTTPException(404)
    if pa.status != "pending":
        raise HTTPException(409, f"已处理: {pa.status}")

    if body.approved:
        tool = registry.find(pa.tool_name)
        result = await tool.call(
            pa.tool_input,
            build_session(supervisor, trace_id=pa.trace_id),
        )
        pa.status = "approved"
    else:
        result = None
        pa.status = "denied"

    pa.reviewed_by = supervisor.id
    pa.reviewed_at = utc_now()
    pa.decision_note = body.note
    await session.commit()
    return {"status": pa.status, "result": result}
```

### 4.4 兼容性

- 现有 `recon_result.reviewed_by="alice"` 与 `users.id="alice"` 字段一致,无需 backfill
- 现有 `audit_log` 不动,审批回放工具调用走原 `audit.log()`,trace_id 沿用
- 现有 9 个 Tool 实现 0 改动,被 REST 和 ws 共享

---

## 5. 前端结构

### 5.1 路由表

```
/login                       LoginPage          (公开)
/dashboard                   DashboardPage      (登录)
                              ├ accountant → AccountantDashboard
                              └ supervisor → SupervisorDashboard
/batches                     BatchListPage      (登录)
/batches/:batchId            BatchDetailPage    (登录) ─ DiffTable + DiffDetailDrawer
/approvals                   ApprovalsPage      (仅 supervisor) ─ ApprovalDecisionDialog
```

### 5.2 目录结构

```
frontend/
├ src/
│  ├ main.tsx                    Vite 入口
│  ├ App.tsx                     Router + Providers (QueryClient + Theme)
│  ├ lib/
│  │  ├ http.ts                  fetch 封装 + JWT 自动带 + 401 → /login
│  │  ├ ws.ts                    WebSocket 客户端(自动重连 + 事件订阅)
│  │  └ schema.ts                zod 类型(对齐后端 pydantic)
│  ├ stores/
│  │  ├ auth-store.ts            zustand: {user, token, login, logout}
│  │  └ ui-store.ts              zustand: {chatDrawerOpen, ...}
│  ├ pages/
│  │  ├ LoginPage.tsx
│  │  ├ DashboardPage.tsx        按 role 渲染两个子组件
│  │  │  ├ AccountantDashboard.tsx   MetricsRow + MyPendingDiffs
│  │  │  └ SupervisorDashboard.tsx   MetricsRow + MyPendingApprovals
│  │  ├ BatchListPage.tsx
│  │  ├ BatchDetailPage.tsx
│  │  └ ApprovalsPage.tsx
│  ├ components/
│  │  ├ AppShell.tsx             顶部 nav + 角色 badge + logout + FloatingChatButton
│  │  ├ AuthGuard.tsx
│  │  ├ RoleGuard.tsx
│  │  ├ MetricCard.tsx
│  │  ├ DiffTable.tsx
│  │  ├ DiffDetailDrawer.tsx     从右侧滑入,含 ReconActions
│  │  ├ ReconActions.tsx         确认/拒绝/重分类按钮组
│  │  ├ ApprovalDecisionDialog.tsx
│  │  ├ DiffTypeTag.tsx
│  │  ├ StatusBadge.tsx
│  │  └ chat/
│  │     ├ FloatingChatButton.tsx
│  │     ├ ChatDrawer.tsx
│  │     ├ MessageBubble.tsx     markdown 渲染 + tool_call/result 折叠
│  │     └ PermissionRequestCard.tsx
│  └ index.css                   Tailwind + shadcn theme
├ index.html
├ vite.config.ts
├ tailwind.config.ts
├ tsconfig.json
└ package.json
```

### 5.3 数据 fetching 策略

使用 **tanstack-query v5**(行业标准, cache + auto refetch + mutation):

```tsx
const { data: batches } = useQuery({
  queryKey: ['batches', { limit: 10 }],
  queryFn: () => http.get('/api/batches?limit=10'),
});

const { mutate: confirm } = useMutation({
  mutationFn: (body) => http.post(`/api/recon/${reconId}/confirm`, body),
  onSuccess: (data) => {
    if (data.status === "pending_approval") {
      toast.info(`已提交审批 (ID: ${data.approval_id})`);
    } else {
      toast.success("已确认");
    }
    queryClient.invalidateQueries({ queryKey: ['recon'] });
  },
});
```

### 5.4 shadcn/ui 组件

`Button` `Input` `Label` `Form` `Card` `Table` `Dialog` `Sheet`(drawer) `Toast`(sonner) `Tabs` `Badge` `Select` — 用 `npx shadcn@latest add` 按需添加。

### 5.5 Drawer/Dialog 风格

3 个 Drawer 都从右侧滑入,宽度 480px:

1. **DiffDetailDrawer** — 点 diff row 弹(完整字段 + 操作按钮)
2. **ApprovalDecisionDialog** — 主管 approve 时弹(原始 tool_input + 决策按钮)
3. **ChatDrawer** — 右下角浮动按钮弹(AI 对话,**应用级单例**, 跨页面不销毁, ws 连接持久)

---

## 6. 关键流转、测试策略与实施分期

### 6.1 测试策略

**后端**:
- 单测覆盖每个 REST endpoint (用 FastAPI TestClient + JWT fixture)
- 集成测覆盖完整异步审批闭环: POST `/api/recon/.../confirm` (amount=15000) → 202 → POST `/api/approvals/.../decide` {approved:true} → 验证 `recon_result.status="confirmed"` + `pending_approvals.status="approved"` + audit_log 三方链
- 现有 57 测试 100% 保持通过
- 改写 `test_ws_permission_ask_*` 对齐新异步行为(ask_user 不再阻塞,return False)

**前端**:
- MVP 不做自动化测试
- 手工 smoke 关键路径:登录 alice → dashboard → batch 详情 → 大额 confirm 收到 202 → 登录 bob → approvals → approve → DB 写入校验
- 后续路线: Playwright e2e (post-MVP)

### 6.2 实施分 3 阶段

每阶段独立可 review、可 merge。

#### 阶段 1: 后端 auth + REST + ws 异步化 (约 1-2 天)

- Alembic 002 迁移: users + pending_approvals + seed
- `recon_agent/shared/auth.py` (JWT HS256 签发/验证 + bcrypt + FastAPI Depends 依赖)
- `recon_agent/agent/rest/` 模块: `auth.py` / `batches.py` / `recon.py` / `approvals.py`
- `recon_agent/agent/app.py` 挂载 routes + JWT middleware
- 改 ws `ask_user` 为异步模式: 写 pending_approvals + 立即 return False
- 改写 `tests/integration/test_ws_end_to_end.py` 的两个 permission 用例
- 新加 `tests/rest/` 单测
- **验收**: curl 完整模拟会计-主管异步审批闭环

#### 阶段 2: 前端 SPA 骨架 (约 2-3 天)

- `frontend/` Vite + React + TS 项目脚手架
- shadcn/ui 初始化 + 12 个组件添加 + Tailwind 配置
- Router + AuthGuard + RoleGuard + zustand stores
- 5 个页面: Login / Dashboard / BatchList / BatchDetail / Approvals
- DiffDetailDrawer + ApprovalDecisionDialog
- 浮动按钮(暂占位,点击 toast"AI 对话即将上线")
- FastAPI `app.mount("/", StaticFiles(directory="frontend/dist"))`
- **验收**: 浏览器纯按钮闭环 alice 提交 → bob 批准

#### 阶段 3: ChatDrawer + 真 LLM 集成 (约 1-2 天)

- ChatDrawer 组件 (MessageList + MessageInput + markdown 渲染 + tool_call/result 折叠)
- `lib/ws.ts` ws 客户端 (自动重连 + 事件订阅)
- PermissionRequestCard (drawer 内嵌"已加入审批"通知)
- e2e smoke: alice 在 dashboard 浮动按钮 → drawer 问 LLM → LLM 调大额 → 后端写 pending → bob 登录 approvals → approve → 工具执行 → audit
- `scripts/smoke_real_llm.py` 改成针对 UI 的 Playwright 版(可选)
- **验收**: 浏览器完整 e2e 真 LLM + 审批闭环

---

## 7. MVP 之外明确不做

- 主管批准后实时推送给会计 (需 SSE 或反向 ws push, post-MVP)
- 工具结果的细粒度权限 (reject_classification 等仍 allow)
- pending_approvals 24h 自动过期清理 (cron job, post-MVP)
- 移动端响应式 (桌面 1280+ 优先)
- 国际化 / 暗色主题
- 真 OIDC (Authentik/Keycloak) 替换本地 JWT
- 多租户隔离

---

## 8. 风险与缓解

| 风险 | 缓解 |
|---|---|
| LLM 拒绝调高风险工具 (smoke 时验证过) | 复核台主交互是按钮 (REST 直调),AI 是辅助。`batch_confirm` 等"无条件 ask"工具仍能在 chat 里跑通审批闭环 |
| 主管不在线时会计 ws 内调用得到"已入队列"提示,体验稍冷 | MVP 接受 — 提示文本明确写"主管会异步处理,稍后查 /approvals 看状态" |
| 异步审批后会计不知道结果 | post-MVP 加反向 ws push;MVP 期会计自己刷 dashboard / 看 audit_log 查 |
| `frontend/dist` 大文件污染 commit | `.gitignore` 加 `frontend/dist/` 和 `frontend/node_modules/` |
