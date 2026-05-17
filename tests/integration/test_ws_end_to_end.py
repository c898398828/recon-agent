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
