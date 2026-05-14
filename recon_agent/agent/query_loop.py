from typing import Any, AsyncIterator, Awaitable, Callable

from .context import build_system_prompt
from .permissions import PermissionEngine
from .session import SessionState
from .tool import ToolRegistry
from recon_agent.shared.audit import audit
from recon_agent.shared.llm import get_llm

AskUserHandler = Callable[..., Awaitable[bool]]


async def _chat_stream(messages: list[dict], system: str, tools: list[dict]) -> AsyncIterator[dict]:
    """Real LLM streaming wrapper. Tests monkeypatch this module-level name."""
    llm = get_llm()
    async for event in llm.stream_text(messages, system, tools):
        yield event


async def query_loop(
    user_msg: str,
    session: SessionState,
    tools: ToolRegistry,
    perm_engine: PermissionEngine,
    ask_user: AskUserHandler,
) -> AsyncIterator[dict]:
    messages: list[dict] = list(session.history) + [{"role": "user", "content": user_msg}]
    system = await build_system_prompt(session)
    tool_schemas = tools.to_anthropic_schema()

    while True:
        # 1. Stream this turn's assistant output.
        assistant_blocks: list[dict] = []
        async for ev in _chat_stream(messages, system, tool_schemas):
            yield ev
            if ev.get("type") == "tool_use":
                assistant_blocks.append({
                    "type": "tool_use",
                    "id": ev["id"],
                    "name": ev["name"],
                    "input": ev["input"],
                })
            elif ev.get("type") == "text":
                assistant_blocks.append({"type": "text", "text": ev["text"]})

        if assistant_blocks:
            messages.append({"role": "assistant", "content": assistant_blocks})

        tool_uses = [b for b in assistant_blocks if b["type"] == "tool_use"]
        if not tool_uses:
            session.history = messages
            return

        # 2. Execute each tool_use, applying permissions + audit.
        tool_results: list[dict] = []
        for tu in tool_uses:
            perm = perm_engine.check(tu["name"], tu["input"], session.user)
            if perm.is_ask:
                yield {
                    "type": "permission_request",
                    "tool": tu["name"],
                    "input": tu["input"],
                    "reason": perm.reason,
                }
                approved = await ask_user(tu, perm.reason)
                if not approved:
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": tu["id"],
                        "is_error": True,
                        "content": "user_denied",
                    })
                    yield {
                        "type": "tool_result",
                        "tool_use_id": tu["id"],
                        "error": "user_denied",
                    }
                    continue
            elif perm.is_deny:
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": tu["id"],
                    "is_error": True,
                    "content": perm.reason,
                })
                yield {
                    "type": "tool_result",
                    "tool_use_id": tu["id"],
                    "error": perm.reason,
                }
                continue

            await audit.log(
                trace_id=session.trace_id,
                actor=f"user:{session.user['id']}",
                action="tool_call",
                target=str(
                    tu["input"].get("recon_id")
                    or tu["input"].get("batch_id")
                    or ""
                ),
                payload={"tool": tu["name"], "input": tu["input"]},
            )

            tool = tools.find(tu["name"])
            try:
                result: Any = await tool.call(tu["input"], session)
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": tu["id"],
                    "content": str(result),
                })
                yield {
                    "type": "tool_result",
                    "tool_use_id": tu["id"],
                    "content": result,
                }
            except Exception as e:  # noqa: BLE001
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": tu["id"],
                    "is_error": True,
                    "content": str(e),
                })
                yield {
                    "type": "tool_result",
                    "tool_use_id": tu["id"],
                    "error": str(e),
                }

        messages.append({"role": "user", "content": tool_results})
