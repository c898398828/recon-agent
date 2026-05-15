"""端到端 WebSocket 测试 — 用预设响应的 FakeLLMClient 模拟"真 LLM"的行为,
验证从 ws 入口经 query_loop / 工具执行 / 权限引擎 / 审计 写出最终 assistant 文本的完整链路。

切到真 LLM 时(LLM_STUB=false + LLM_PROTOCOL=openai/anthropic + SECRET_KEY=...)走
完全相同的代码路径,差异仅在 stream_text 的事件来源。
"""

from datetime import datetime, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from recon_agent.agent.app import app
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.llm import FakeLLMClient, reset_llm_for_test
from recon_agent.shared.orm import AuditLog, ReconBatch, ReconResult


_E2E_BATCH_ID = "it-e2e-1"
_E2E_DIFF_RECON_ID = "r-it-e2e-1-big"


@pytest.fixture(autouse=True)
def _fresh_global_engine():
    """每个 ws 测试前后都强制重置全局 engine。

    根因:TestClient 是同步 portal 跨到 ASGI app 的内部 anyio loop。每个
    TestClient 实例创建/销毁都是一个新 portal loop。SessionLocal 的全局
    engine 第一次 bind 到某个 portal loop 后,下次 TestClient 启动新 loop
    时,池里的连接对象状态会触发 "attached to a different loop"。

    Workaround:每个 ws test 前/后都 asyncio.run(engine.dispose()),保证
    下一次访问 SessionLocal 时 engine.pool 完全清空、重新 bind。

    asyncpg 在 Windows ProactorEventLoop 上,被关闭后的 transport GC 时
    `_proactor.send` 是 None 触发 AttributeError;这些异常对测试正确性
    无影响,只是清理时的"装殓"噪音,直接静默吞掉。
    """
    import asyncio

    from recon_agent.shared.db import engine

    async def _dispose():
        try:
            await engine.dispose()
        except (RuntimeError, AttributeError):
            pass

    def _safe_run():
        try:
            asyncio.run(_dispose())
        except (RuntimeError, AttributeError):
            pass

    _safe_run()
    yield
    _safe_run()


@pytest.fixture
def seed_batch_with_diff():
    """同步 seed:一个 success 批次 + 一条 15000 元金额差异,供端到端工具调用使用。

    **不使用** `recon_agent.shared.db.SessionLocal`,因为这个 fixture 跑在
    `asyncio.run()` 的临时 loop 上,而 ws 端测试 body 内 TestClient 跑在
    自己的 portal loop 上,共用 engine 会触发跨 loop bind 错误。这里每次
    都新建独立的 async engine + 立即 dispose,保证 SessionLocal 的全局
    engine 不被本 fixture 污染。
    """
    import asyncio

    from sqlalchemy.ext.asyncio import (
        AsyncSession,
        async_sessionmaker,
        create_async_engine,
    )

    from recon_agent.shared.config import settings

    async def _run(action):
        engine = create_async_engine(settings.database_url, poolclass=None)
        try:
            factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
            async with factory() as s:
                await action(s)
        finally:
            await engine.dispose()

    async def _setup(s):
        await s.execute(delete(ReconResult).where(ReconResult.batch_id == _E2E_BATCH_ID))
        await s.execute(delete(AuditLog).where(AuditLog.trace_id == _E2E_BATCH_ID))
        await s.execute(delete(ReconBatch).where(ReconBatch.batch_id == _E2E_BATCH_ID))
        await s.commit()
        now = datetime.now(timezone.utc)
        s.add(ReconBatch(
            batch_id=_E2E_BATCH_ID, trigger_type="cron",
            started_at=now, finished_at=now, status="success",
            summary={
                "matches_count": 47,
                "diffs_count": 3,
                "diffs_by_type": {"TIMING": 2, "AMOUNT": 1},
            },
        ))
        s.add(ReconResult(
            recon_id=_E2E_DIFF_RECON_ID, batch_id=_E2E_BATCH_ID,
            trace_id=_E2E_BATCH_ID,
            biz_keys=["ORD-BIG"], entry_ids=["f-big"],
            status="diff", diff_type="AMOUNT",
            diff_amount=Decimal("15000.00"), confidence=0.5,
            match_path={"source": "llm"},
        ))
        await s.commit()

    async def _teardown(s):
        await s.execute(delete(ReconResult).where(ReconResult.batch_id == _E2E_BATCH_ID))
        await s.execute(delete(AuditLog).where(AuditLog.trace_id == _E2E_BATCH_ID))
        await s.execute(delete(ReconBatch).where(ReconBatch.batch_id == _E2E_BATCH_ID))
        await s.commit()

    asyncio.run(_run(_setup))
    yield _E2E_BATCH_ID
    asyncio.run(_run(_teardown))


def _drain_until(ws, target_type: str, max_events: int = 20):
    """收事件直到 type == target_type 或越界。返回收集到的所有事件。"""
    events = []
    for _ in range(max_events):
        ev = ws.receive_json()
        events.append(ev)
        if ev.get("type") == target_type:
            return events
    raise AssertionError(f"未在 {max_events} 个事件内收到 {target_type}: {events}")


def test_ws_message_invokes_tool_and_returns_assistant_text(seed_batch_with_diff):
    """普通对话:user_message → LLM 调 query_recon_summary → 工具结果 → LLM 总结 → assistant_chunk → turn_end"""
    # 准备 2 轮 LLM 响应:
    # 第 1 轮:LLM 决定调用 query_recon_summary 工具
    # 第 2 轮:LLM 看到工具结果后,生成自然语言总结
    fake = FakeLLMClient(responses=[
        {"tool_use": {"id": "tu-summary-1", "name": "query_recon_summary", "input": {}}},
        {"text": "最近批次共 47 条匹配 + 3 条差异(2 个时点 + 1 个金额),整体匹配率 94%。"},
    ])
    reset_llm_for_test(fake)

    client = TestClient(app)
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "user_message", "content": "最近一次对账批次什么情况?"})
        events = _drain_until(ws, "turn_end")

    types = [e["type"] for e in events]
    assert "tool_call" in types, f"应该有 tool_call,实际: {types}"
    assert "tool_result" in types, f"应该有 tool_result,实际: {types}"
    assert "assistant_chunk" in types, f"应该有 assistant_chunk,实际: {types}"
    assert types[-1] == "turn_end"

    tool_call = next(e for e in events if e["type"] == "tool_call")
    assert tool_call["tool"] == "query_recon_summary"

    tool_result = next(e for e in events if e["type"] == "tool_result")
    assert "content" in tool_result
    # 工具真的查到了 seed 的批次
    content = tool_result["content"]
    assert content.get("batch_id") == _E2E_BATCH_ID
    assert content.get("matches_count") == 47

    assistant_chunk = next(e for e in events if e["type"] == "assistant_chunk")
    assert "47" in assistant_chunk["text"]


def test_ws_permission_ask_grants_via_response(seed_batch_with_diff):
    """权限审批闭环:LLM 调 confirm_diff (amount=15000) → 服务端发 tool_call + permission_request → 客户端发 permission_response approved=true → 工具执行 → assistant 总结.

    实际事件顺序:tool_call → permission_request → (await response) → tool_result → assistant_chunk → turn_end
    (query_loop 先 stream LLM 输出产生 tool_call 事件,然后才到权限检查阶段产生 permission_request)
    """
    fake = FakeLLMClient(responses=[
        # 第 1 轮:LLM 决定确认这笔 15000 元差异
        {"tool_use": {
            "id": "tu-confirm-1",
            "name": "confirm_diff",
            "input": {
                "recon_id": _E2E_DIFF_RECON_ID,
                "amount": 15000,
                "note": "已与业务核对,优惠券导致",
            },
        }},
        # 第 2 轮:LLM 看到工具结果生成总结
        {"text": "已确认 r-it-e2e-1-big 这条 15000 元差异,标记为 confirmed。"},
    ])
    reset_llm_for_test(fake)

    client = TestClient(app)
    with client.websocket_connect("/ws") as ws:
        ws.send_json({
            "type": "user_message",
            "content": f"确认 {_E2E_DIFF_RECON_ID} 这条差异,金额 15000",
        })
        # 排干到 permission_request — 路上应有 tool_call
        pre_events = _drain_until(ws, "permission_request")
        pre_types = [e["type"] for e in pre_events]
        assert "tool_call" in pre_types, f"应在 permission_request 前看到 tool_call,实际: {pre_types}"
        perm_req = pre_events[-1]
        assert perm_req["tool"] == "confirm_diff"
        assert "1 万元" in perm_req["reason"] or "10000" in perm_req["reason"] or "主管" in perm_req["reason"]
        tu_id = perm_req["tool_use_id"]

        # 客户端 approve
        ws.send_json({
            "type": "permission_response",
            "tool_use_id": tu_id,
            "approved": True,
        })

        # 排干到 turn_end — 路上应有 tool_result + assistant_chunk
        post_events = _drain_until(ws, "turn_end")

    post_types = [e["type"] for e in post_events]
    assert "tool_result" in post_types, f"approve 后应有 tool_result,实际: {post_types}"
    assert "assistant_chunk" in post_types
    tool_result = next(e for e in post_events if e["type"] == "tool_result")
    # 工具成功执行,返回 confirmed 状态(DB 写入由 ConfirmDiffTool 的单测保证)
    content = tool_result.get("content")
    assert content is not None, f"approve 路径应有 content,实际: {tool_result}"
    assert content.get("status") == "confirmed"
    assert content.get("recon_id") == _E2E_DIFF_RECON_ID


def test_ws_permission_ask_denied_does_not_execute_tool(seed_batch_with_diff):
    """权限审批闭环 ─ 拒绝路径:主管拒绝后工具不执行,但仍走完轮次(tool_result with error + 第二轮 assistant 解释).

    事件顺序:tool_call → permission_request → (deny) → tool_result(error=user_denied) → assistant_chunk → turn_end
    """
    fake = FakeLLMClient(responses=[
        {"tool_use": {
            "id": "tu-confirm-deny",
            "name": "confirm_diff",
            "input": {
                "recon_id": _E2E_DIFF_RECON_ID,
                "amount": 15000,
                "note": "尝试确认",
            },
        }},
        {"text": "审批未通过,差异保持原状。"},
    ])
    reset_llm_for_test(fake)

    client = TestClient(app)
    with client.websocket_connect("/ws") as ws:
        ws.send_json({
            "type": "user_message",
            "content": "尝试确认大额差异",
        })
        pre_events = _drain_until(ws, "permission_request")
        assert "tool_call" in [e["type"] for e in pre_events]
        perm_req = pre_events[-1]
        tu_id = perm_req["tool_use_id"]

        # 拒绝
        ws.send_json({
            "type": "permission_response",
            "tool_use_id": tu_id,
            "approved": False,
        })

        post_events = _drain_until(ws, "turn_end")

    # 工具被拒绝,tool_result 应携带 error
    tool_results = [e for e in post_events if e["type"] == "tool_result"]
    assert len(tool_results) == 1, f"deny 路径应有 1 条 tool_result,实际: {post_events}"
    assert tool_results[0].get("error") == "user_denied"
    # DB 状态没变 — 由 ConfirmDiffTool 单测保证(只 confirmed 路径才会改 status)
