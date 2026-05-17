import asyncio
import json
import uuid
from decimal import Decimal

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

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
    await ws.accept()
    session = SessionState(
        session_id=str(uuid.uuid4()),
        trace_id=str(uuid.uuid4()),
        user={"id": "alice", "role": "accountant", "name": "Alice"},  # TODO: real auth
    )
    registry = _build_registry()
    perm = PermissionEngine(rules=_build_default_rules())

    pending_approvals: dict[str, asyncio.Future] = {}

    async def ask_user(tool_use: dict, reason: str) -> bool:
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        tu_id = tool_use["id"]
        pending_approvals[tu_id] = fut
        await ws.send_json({
            "type": wp.PERMISSION_REQUEST,
            "tool": tool_use["name"],
            "input": tool_use["input"],
            "reason": reason,
            "tool_use_id": tu_id,
        })
        try:
            return await asyncio.wait_for(fut, timeout=300)
        except asyncio.TimeoutError:
            pending_approvals.pop(tu_id, None)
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
                tu_id = msg.get("tool_use_id")
                fut = pending_approvals.pop(tu_id, None)
                if fut is not None and not fut.done():
                    fut.set_result(bool(msg.get("approved")))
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
