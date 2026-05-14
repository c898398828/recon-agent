import pytest
from recon_agent.agent.query_loop import query_loop, AskUserHandler  # noqa: F401
from recon_agent.agent.session import SessionState
from recon_agent.agent.tool import Tool, ToolRegistry
from recon_agent.agent.permissions import PermissionEngine


class StubTool(Tool):
    name = "stub_count"
    description = "returns count"
    input_schema = {"type": "object", "properties": {}}

    async def call(self, input, session):
        return {"count": 42}


class FakeChat:
    """Two-turn fake: 第一轮发 tool_use, 第二轮发结束消息。"""

    def __init__(self):
        self.turn = 0

    async def stream(self, messages, system, tools):
        if self.turn == 0:
            self.turn = 1
            yield {"type": "tool_use", "id": "tu-1", "name": "stub_count", "input": {}}
        else:
            yield {"type": "text", "text": "总数是 42。"}
            yield {"type": "stop", "stop_reason": "end_turn"}


@pytest.mark.asyncio
async def test_query_loop_executes_tool_then_responds(monkeypatch):
    monkeypatch.setattr(
        "recon_agent.agent.query_loop._chat_stream", FakeChat().stream,
    )
    session = SessionState(
        session_id="s1", trace_id="qtest-1",
        user={"id": "alice", "role": "accountant", "name": "Alice"},
    )
    reg = ToolRegistry([StubTool()])
    perm = PermissionEngine(rules=[])

    async def ask_yes(*a, **kw):
        return True

    events = []
    async for ev in query_loop("总数?", session, reg, perm, ask_user=ask_yes):
        events.append(ev)
    types = [e.get("type") for e in events]
    assert "tool_use" in types
    assert "tool_result" in types
    assert any("42" in str(e) for e in events)
