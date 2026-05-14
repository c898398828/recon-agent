from abc import ABC, abstractmethod
from typing import Any, Literal

PermissionLevel = Literal["L0", "L1", "L2"]


class Tool(ABC):
    name: str
    description: str
    input_schema: dict
    permission_level: PermissionLevel = "L0"

    @abstractmethod
    async def call(self, input: dict, session: Any) -> Any:
        ...


class ToolRegistry:
    def __init__(self, tools: list[Tool]):
        self._by_name = {t.name: t for t in tools}

    def find(self, name: str) -> Tool | None:
        return self._by_name.get(name)

    def all(self) -> list[Tool]:
        return list(self._by_name.values())

    def to_anthropic_schema(self) -> list[dict]:
        return [
            {"name": t.name, "description": t.description, "input_schema": t.input_schema}
            for t in self._by_name.values()
        ]
