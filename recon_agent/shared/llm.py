import json
from typing import Protocol
from anthropic import AsyncAnthropic
from .config import settings


class LLMClient(Protocol):
    async def complete_json(self, messages: list[dict], schema: dict) -> dict: ...
    async def stream_text(self, messages: list[dict], system: str, tools: list[dict]): ...


class FakeLLMClient:
    def __init__(self, responses: list[dict] | None = None):
        self.responses = responses or [{}]
        self.calls = []

    async def complete_json(self, messages, schema):
        self.calls.append({"messages": messages, "schema": schema})
        return self.responses.pop(0) if self.responses else {}

    async def stream_text(self, messages, system, tools):
        for r in self.responses:
            yield {"type": "content_block_delta", "delta": {"text": json.dumps(r)}}


class AnthropicLLMClient:
    def __init__(self):
        self._client = AsyncAnthropic(api_key=settings.anthropic_api_key)

    async def complete_json(self, messages, schema):
        msg = await self._client.messages.create(
            model=settings.llm_model, max_tokens=1024, messages=messages,
        )
        return json.loads(msg.content[0].text)

    async def stream_text(self, messages, system, tools):
        async with self._client.messages.stream(
            model=settings.llm_model, max_tokens=4096,
            system=system, messages=messages, tools=tools,
        ) as stream:
            async for event in stream:
                yield event


_instance: LLMClient | None = None


def get_llm() -> LLMClient:
    global _instance
    if _instance is None:
        _instance = FakeLLMClient() if settings.llm_stub else AnthropicLLMClient()
    return _instance


def reset_llm_for_test(client: LLMClient) -> None:
    global _instance
    _instance = client
