import asyncio
import json
import uuid
from decimal import Decimal

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect

from . import ws_protocol as wp
from .permissions import PermissionEngine, PermissionRule
from .query_loop import query_loop
from .rest import approvals as rest_approvals
from .rest import auth as rest_auth
from .rest import batches as rest_batches
from .rest import recon as rest_recon
from .session import SessionState
from .tool import ToolRegistry

app = FastAPI(title="recon-agent")

app.include_router(rest_auth.router)
app.include_router(rest_batches.router)
app.include_router(rest_recon.router)
app.include_router(rest_approvals.router)


def _build_default_rules() -> list[PermissionRule]:
    return [
        PermissionRule(
            tool_name="confirm_diff",
            matcher=lambda inp, ctx: Decimal(str(inp.get("amount", 0))) >= Decimal("10000"),
            decision="ask",
            reason="单笔金额 >= 1 万元需主管二级审批 (PRD F5.2)",
        ),
        PermissionRule(
            tool_name="batch_confirm",
            matcher=lambda inp, ctx: True,
            decision="ask",
            reason="批量操作强制确认",
        ),
        PermissionRule(
            tool_name="trigger_rerun",
            matcher=lambda inp, ctx: True,
            decision="ask",
            reason="重跑会覆盖现有结果",
        ),
    ]


def _build_registry() -> ToolRegistry:
    from .tools.query_recon_summary import QueryReconSummaryTool
    from .tools.query_diff_detail import QueryDiffDetailTool
    from .tools.replay_match_path import ReplayMatchPathTool
    from .tools.explain_diff import ExplainDiffTool
    from .tools.query_history import QueryHistoryTool
    from .tools.confirm_diff import ConfirmDiffTool
    from .tools.reject_classification import RejectClassificationTool
    from .tools.batch_confirm import BatchConfirmTool
    from .tools.trigger_rerun import TriggerRerunTool
    return ToolRegistry([
        QueryReconSummaryTool(), QueryDiffDetailTool(),
        ReplayMatchPathTool(), ExplainDiffTool(), QueryHistoryTool(),
        ConfirmDiffTool(), RejectClassificationTool(),
        BatchConfirmTool(), TriggerRerunTool(),
    ])


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    # 鉴权:?token=... 解析,失败拒绝。兼容模式:无 token 默认回退到 alice
    # (便于 wscat 调试 + 不破坏既有 e2e 测试的 FK — anonymous 不在 users 表)。
    token = ws.query_params.get("token")
    user_id = "alice"
    user_role = "accountant"
    user_name = "Alice"
    if token:
        try:
            from recon_agent.shared.auth import decode_token
            payload = decode_token(token)
            user_id = payload["sub"]
            user_role = payload["role"]
            user_name = user_id.title()
        except Exception:
            await ws.close(code=4401)
            return

    await ws.accept()
    session = SessionState(
        session_id=str(uuid.uuid4()),
        trace_id=str(uuid.uuid4()),
        user={"id": user_id, "role": user_role, "name": user_name},
    )
    registry = _build_registry()
    perm = PermissionEngine(rules=_build_default_rules())

    pending_approvals: dict[str, asyncio.Future] = {}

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

    async def process_user_message(content: str) -> None:
        """跑一轮 query_loop 并把事件转发到 ws。在 background task 中执行,
        这样主循环可以继续 receive 来处理 PERMISSION_RESPONSE。"""
        try:
            async for ev in query_loop(
                content, session, registry, perm, ask_user,
            ):
                if ev.get("type") == "text":
                    await ws.send_json({"type": wp.ASSISTANT_CHUNK, "text": ev["text"]})
                elif ev.get("type") == "tool_use":
                    await ws.send_json({
                        "type": wp.TOOL_CALL,
                        "tool": ev["name"],
                        "input": ev["input"],
                        "id": ev["id"],
                    })
                elif ev.get("type") == "tool_result":
                    await ws.send_json({"type": wp.TOOL_RESULT, **ev})
                elif ev.get("type") == "permission_request":
                    pass  # already sent inside ask_user
            await ws.send_json({"type": wp.TURN_END})
        except Exception as e:  # noqa: BLE001
            try:
                await ws.send_json({"type": "error", "message": f"query_loop 失败: {e}"})
            except Exception:  # noqa: BLE001
                pass

    current_task: asyncio.Task | None = None
    try:
        while True:
            raw = await ws.receive_text()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                await ws.send_json({
                    "type": "error",
                    "message": (
                        '需要 JSON 格式,例如 '
                        '{"type": "user_message", "content": "你的问题"}'
                    ),
                })
                continue
            if not isinstance(msg, dict) or "type" not in msg:
                await ws.send_json({
                    "type": "error",
                    "message": "消息缺少 type 字段",
                })
                continue
            msg_type = msg["type"]
            if msg_type == wp.PERMISSION_RESPONSE:
                # 异步队列模型下,permission_response 通过 REST POST /api/approvals/{id}/decide
                # 走,不再通过 ws。但旧 client 可能仍发 → 忽略不报错。
                continue
            if msg_type == wp.USER_MESSAGE:
                # 简单串行:上一轮还在跑就拒绝新消息(避免 future 错乱)
                if current_task is not None and not current_task.done():
                    await ws.send_json({
                        "type": "error",
                        "message": "上一轮对话尚未完成,请等待 turn_end 后再发",
                    })
                    continue
                content = msg.get("content", "")
                current_task = asyncio.create_task(process_user_message(content))
                continue
            await ws.send_json({
                "type": "error",
                "message": f"未知消息类型: {msg_type}",
            })
    except WebSocketDisconnect:
        if current_task is not None and not current_task.done():
            current_task.cancel()
        # 拒掉所有还在等的 ask_user future,避免泄漏
        for fut in pending_approvals.values():
            if not fut.done():
                fut.cancel()
        return


# --- SPA static (must be mounted AFTER all /api routes + /ws + /health) ---
from pathlib import Path  # noqa: E402

from fastapi.responses import FileResponse  # noqa: E402

_dist = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if _dist.exists():
    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str):
        # /api/* 和 /ws / /health 等已注册路由由原 handler 处理;未命中的让其 404
        if full_path.startswith(("api/", "ws", "health")) or full_path in ("api", "ws", "health"):
            raise HTTPException(status_code=404, detail="Not Found")
        # 真实静态文件(assets/* / favicon / index.html 等)
        candidate = _dist / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        # 否则交给 React Router 处理 (/login, /batches/:id 等深链刷新)
        return FileResponse(_dist / "index.html")
