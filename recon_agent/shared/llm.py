import json
from typing import AsyncIterator, Protocol

from anthropic import AsyncAnthropic

from .config import settings


# 归一化事件协议（query_loop 消费）：
#   {"type": "text", "text": str}
#   {"type": "tool_use", "id": str, "name": str, "input": dict}
#   {"type": "stop", "stop_reason": str}


class LLMClient(Protocol):
    async def complete_json(self, messages: list[dict], schema: dict) -> dict: ...
    async def stream_text(
        self, messages: list[dict], system: str, tools: list[dict]
    ) -> AsyncIterator[dict]: ...


class FakeLLMClient:
    """测试用桩：按 responses 顺序回放归一化事件。

    每个 response 形如 {"text": "...", "tool_use": {"id","name","input"}}；
    缺省字段会被忽略。complete_json 仍按原契约返回字典。
    """

    def __init__(self, responses: list[dict] | None = None):
        self.responses = responses or [{}]
        self.calls: list[dict] = []

    async def complete_json(self, messages, schema):
        self.calls.append({"messages": messages, "schema": schema})
        return self.responses.pop(0) if self.responses else {}

    async def stream_text(self, messages, system, tools):
        self.calls.append({"messages": messages, "system": system, "tools": tools})
        if not self.responses:
            yield {"type": "stop", "stop_reason": "end_turn"}
            return
        r = self.responses.pop(0)
        if "text" in r:
            yield {"type": "text", "text": r["text"]}
        if "tool_use" in r:
            tu = r["tool_use"]
            yield {
                "type": "tool_use",
                "id": tu.get("id", "tu-fake"),
                "name": tu["name"],
                "input": tu.get("input", {}),
            }
        yield {"type": "stop", "stop_reason": r.get("stop_reason", "end_turn")}


class AnthropicLLMClient:
    """官方 Anthropic SDK；支持 base_url 透传到自建/兼容端点。"""

    def __init__(self):
        api_key = settings.secret_key or settings.anthropic_api_key
        kwargs = {"api_key": api_key}
        if settings.base_url:
            kwargs["base_url"] = settings.base_url
        self._client = AsyncAnthropic(**kwargs)

    async def complete_json(self, messages, schema):
        msg = await self._client.messages.create(
            model=settings.llm_model, max_tokens=1024, messages=messages,
        )
        return json.loads(msg.content[0].text)

    async def stream_text(self, messages, system, tools):
        # 把 Anthropic 原生事件归一化为 query_loop 协议。
        async with self._client.messages.stream(
            model=settings.llm_model, max_tokens=4096,
            system=system, messages=messages, tools=tools,
        ) as stream:
            tool_use_buf: dict[str, dict] = {}
            async for event in stream:
                etype = getattr(event, "type", None)
                if etype == "content_block_start":
                    block = getattr(event, "content_block", None)
                    if block is not None and getattr(block, "type", None) == "tool_use":
                        tool_use_buf[event.index] = {
                            "id": block.id,
                            "name": block.name,
                            "input_json": "",
                        }
                elif etype == "content_block_delta":
                    delta = getattr(event, "delta", None)
                    dtype = getattr(delta, "type", None) if delta is not None else None
                    if dtype == "text_delta":
                        yield {"type": "text", "text": delta.text}
                    elif dtype == "input_json_delta":
                        buf = tool_use_buf.get(event.index)
                        if buf is not None:
                            buf["input_json"] += getattr(delta, "partial_json", "") or ""
                elif etype == "content_block_stop":
                    buf = tool_use_buf.pop(event.index, None)
                    if buf is not None:
                        try:
                            inp = json.loads(buf["input_json"] or "{}")
                        except json.JSONDecodeError:
                            inp = {}
                        yield {
                            "type": "tool_use",
                            "id": buf["id"],
                            "name": buf["name"],
                            "input": inp,
                        }
                elif etype == "message_stop":
                    yield {"type": "stop", "stop_reason": "end_turn"}


class OpenAILLMClient:
    """OpenAI Chat Completions 协议（含兼容代理：DeepSeek、OneAPI、自建网关等）。"""

    def __init__(self):
        from openai import AsyncOpenAI  # 延迟导入：仅 protocol=openai 时需要

        self._client = AsyncOpenAI(
            api_key=settings.secret_key or settings.anthropic_api_key,
            base_url=settings.base_url or None,
        )

    @staticmethod
    def _to_openai_tools(tools: list[dict]) -> list[dict]:
        # query_loop 提供的是 Anthropic 风格 schema，包装成 OpenAI function tool。
        return [
            {
                "type": "function",
                "function": {
                    "name": t["name"],
                    "description": t.get("description", ""),
                    "parameters": t.get("input_schema", {"type": "object"}),
                },
            }
            for t in tools or []
        ]

    @staticmethod
    def _to_openai_messages(system: str, messages: list[dict]) -> list[dict]:
        out: list[dict] = []
        if system:
            out.append({"role": "system", "content": system})
        for m in messages:
            content = m.get("content")
            if isinstance(content, str):
                out.append({"role": m["role"], "content": content})
                continue
            # Anthropic 风格的 content blocks → OpenAI 文本拼接 + tool 调用结构
            if m["role"] == "assistant" and isinstance(content, list):
                text_parts: list[str] = []
                tool_calls: list[dict] = []
                for b in content:
                    if b.get("type") == "text":
                        text_parts.append(b.get("text", ""))
                    elif b.get("type") == "tool_use":
                        tool_calls.append({
                            "id": b["id"],
                            "type": "function",
                            "function": {
                                "name": b["name"],
                                "arguments": json.dumps(b.get("input", {})),
                            },
                        })
                msg: dict = {"role": "assistant", "content": "\n".join(text_parts) or None}
                if tool_calls:
                    msg["tool_calls"] = tool_calls
                out.append(msg)
            elif m["role"] == "user" and isinstance(content, list):
                # tool_result 块 → OpenAI 的 role=tool 多条消息
                for b in content:
                    if b.get("type") == "tool_result":
                        out.append({
                            "role": "tool",
                            "tool_call_id": b["tool_use_id"],
                            "content": str(b.get("content", "")),
                        })
                    elif b.get("type") == "text":
                        out.append({"role": "user", "content": b.get("text", "")})
            else:
                out.append({"role": m["role"], "content": str(content)})
        return out

    async def complete_json(self, messages, schema):
        resp = await self._client.chat.completions.create(
            model=settings.llm_model,
            messages=self._to_openai_messages("", messages),
            response_format={"type": "json_object"},
            max_tokens=1024,
        )
        return json.loads(resp.choices[0].message.content or "{}")

    async def stream_text(self, messages, system, tools):
        stream = await self._client.chat.completions.create(
            model=settings.llm_model,
            messages=self._to_openai_messages(system, messages),
            tools=self._to_openai_tools(tools),
            stream=True,
            max_tokens=4096,
        )
        # OpenAI stream 把 tool_calls 的参数分片在多个 delta 中累加。
        tool_buf: dict[int, dict] = {}
        async for chunk in stream:
            if not chunk.choices:
                continue
            choice = chunk.choices[0]
            delta = choice.delta
            if getattr(delta, "content", None):
                yield {"type": "text", "text": delta.content}
            for tc in getattr(delta, "tool_calls", None) or []:
                idx = tc.index
                buf = tool_buf.setdefault(
                    idx, {"id": None, "name": None, "args": ""}
                )
                if tc.id:
                    buf["id"] = tc.id
                fn = getattr(tc, "function", None)
                if fn is not None:
                    if getattr(fn, "name", None):
                        buf["name"] = fn.name
                    if getattr(fn, "arguments", None):
                        buf["args"] += fn.arguments
            if choice.finish_reason is not None:
                for buf in tool_buf.values():
                    if buf["name"]:
                        try:
                            inp = json.loads(buf["args"] or "{}")
                        except json.JSONDecodeError:
                            inp = {}
                        yield {
                            "type": "tool_use",
                            "id": buf["id"] or f"tu-{idx}",
                            "name": buf["name"],
                            "input": inp,
                        }
                tool_buf.clear()
                yield {"type": "stop", "stop_reason": choice.finish_reason}


_instance: LLMClient | None = None


def _build_client() -> LLMClient:
    if settings.llm_stub:
        return FakeLLMClient()
    proto = (settings.llm_protocol or "anthropic").lower()
    if proto == "openai":
        return OpenAILLMClient()
    if proto == "anthropic":
        return AnthropicLLMClient()
    raise ValueError(
        f"Unsupported LLM_PROTOCOL={settings.llm_protocol!r}; expected 'anthropic' or 'openai'."
    )


def get_llm() -> LLMClient:
    global _instance
    if _instance is None:
        _instance = _build_client()
    return _instance


def reset_llm_for_test(client: LLMClient) -> None:
    global _instance
    _instance = client