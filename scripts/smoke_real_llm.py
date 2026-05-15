"""Smoke-test the real-LLM end-to-end path through the WebSocket agent.

Usage:
    1. Configure .env: LLM_STUB=false, LLM_PROTOCOL=anthropic|openai,
       SECRET_KEY=... (or ANTHROPIC_API_KEY), and BASE_URL if needed.
    2. docker compose up -d  &&  alembic upgrade head
    3. py scripts/smoke_real_llm.py

Walks the same code path the production WS endpoint uses (ws_protocol →
query_loop → tool registry → permission engine → audit), only the LLM
events come from the real provider instead of FakeLLMClient.
"""
import asyncio
import json
import sys
from datetime import datetime, timezone
from decimal import Decimal

# Windows 控制台默认 GBK,流式 LLM 输出和中文 print 都需要 UTF-8
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

from fastapi.testclient import TestClient
from sqlalchemy import delete

from recon_agent.agent.app import app
from recon_agent.shared.config import settings
from recon_agent.shared.orm import AuditLog, ReconBatch, ReconResult


BATCH_ID = "smoke-real-llm"
RECON_ID = "smoke-r-1"


async def seed() -> None:
    """用独立 engine seed,避免污染全局 SessionLocal 的连接池
    (TestClient 之后用的是 portal loop,共享 engine 会跨 loop 崩)。"""
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    engine = create_async_engine(settings.database_url)
    try:
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as s:
            await s.execute(delete(ReconResult).where(ReconResult.batch_id == BATCH_ID))
            await s.execute(delete(AuditLog).where(AuditLog.trace_id == BATCH_ID))
            await s.execute(delete(ReconBatch).where(ReconBatch.batch_id == BATCH_ID))
            await s.commit()
            now = datetime.now(timezone.utc)
            s.add(ReconBatch(
                batch_id=BATCH_ID, trigger_type="cron",
                started_at=now, finished_at=now, status="success",
                summary={
                    "matches_count": 47,
                    "diffs_count": 3,
                    "diffs_by_type": {"TIMING": 2, "AMOUNT": 1},
                },
            ))
            s.add(ReconResult(
                recon_id=RECON_ID, batch_id=BATCH_ID, trace_id=BATCH_ID,
                biz_keys=["ORD-SMOKE"], entry_ids=["f-smoke"],
                status="diff", diff_type="AMOUNT",
                diff_amount=Decimal("15000.00"), confidence=0.5,
                match_path={"source": "smoke"},
            ))
            await s.commit()
    finally:
        await engine.dispose()


async def _reset_engine() -> None:
    """两次 TestClient 之间也需要重置 — 第一次 portal loop 死了,
    全局 engine 池里残留的连接对下一次新 portal loop 是无效的。"""
    from recon_agent.shared.db import engine
    try:
        await engine.dispose()
    except Exception:  # noqa: BLE001
        pass


def run_dialog(question: str, *, auto_approve: bool = True, max_events: int = 200) -> None:
    print(f"\n{'=' * 60}")
    print(f">>> USER: {question}")
    print('=' * 60)
    client = TestClient(app)
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "user_message", "content": question})
        for _ in range(max_events):
            ev = ws.receive_json()
            etype = ev.get("type")
            if etype == "tool_call":
                inp_str = json.dumps(ev["input"], ensure_ascii=False)
                if len(inp_str) > 200:
                    inp_str = inp_str[:200] + "..."
                print(f"\n  [tool_call] {ev['tool']}({inp_str})")
            elif etype == "permission_request":
                print(f"\n  [permission_request] {ev['reason']}")
                ws.send_json({
                    "type": "permission_response",
                    "tool_use_id": ev["tool_use_id"],
                    "approved": auto_approve,
                })
                print(f"  -> auto_{'approve' if auto_approve else 'deny'}")
            elif etype == "tool_result":
                err = ev.get("error")
                if err:
                    print(f"  [tool_result] ERROR: {err}")
                else:
                    content = ev.get("content")
                    cs = json.dumps(content, ensure_ascii=False, default=str)
                    if len(cs) > 300:
                        cs = cs[:300] + "..."
                    print(f"  [tool_result] {cs}")
            elif etype == "assistant_chunk":
                print(ev["text"], end="", flush=True)
            elif etype == "turn_end":
                print("\n  [turn_end]")
                return
            elif etype == "error":
                print(f"\n  [error] {ev.get('message')}")
                return
        print(f"\n  ! 超出 max_events={max_events},强制结束")


def main() -> None:
    if settings.llm_stub:
        print("⚠️  LLM_STUB=true,无法验证真 LLM。请把 .env 改成 LLM_STUB=false")
        sys.exit(1)
    print(f"协议:{settings.llm_protocol}  模型:{settings.llm_model}")
    print(f"端点:{settings.base_url or '<SDK 默认>'}")
    has_key = bool(settings.secret_key or settings.anthropic_api_key)
    print(f"key:{'已配' if has_key else '缺失!'}")
    if not has_key:
        sys.exit(1)

    asyncio.run(seed())
    print(f"[OK] seed 完成:batch_id={BATCH_ID}  diff recon_id={RECON_ID} (amount=15000)")

    # 场景 1:简单查询 — 期望 LLM 调用 query_recon_summary
    run_dialog("最近一次对账批次什么情况?简短总结一下。")

    # 同进程多次 TestClient 共享全局 engine,前一个 portal loop 死了之后池里
    # 还有它的 asyncpg 连接;新 portal loop 用不了。生产单 uvicorn 长 loop
    # 没这个问题,只是脚本里跑两轮要手动重置。
    asyncio.run(_reset_engine())

    # 场景 2:权限闭环 — confirm_diff 的工具描述就明说"≥ 1 万元会被拦截",真 LLM
    # 看到会自觉避让,反复警告不肯调。改用 batch_confirm:它的权限规则是无条件
    # ask (matcher=lambda: True),LLM 没"会被拦截"借口可用。
    run_dialog(
        f"批量确认 batch_id={BATCH_ID} 下的所有差异,最多 10 条。"
        "请调用 batch_confirm 工具完成。",
        auto_approve=True,
        max_events=80,
    )


if __name__ == "__main__":
    main()
