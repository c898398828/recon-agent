from dataclasses import dataclass
from typing import Callable, Literal

Decision = Literal["allow", "deny", "ask"]


@dataclass(frozen=True)
class PermissionResult:
    decision: Decision
    reason: str = ""

    @property
    def is_ask(self) -> bool:
        return self.decision == "ask"

    @property
    def is_deny(self) -> bool:
        return self.decision == "deny"


@dataclass(frozen=True)
class PermissionRule:
    tool_name: str
    matcher: Callable[[dict, dict], bool]
    decision: Decision
    reason: str


class PermissionEngine:
    def __init__(self, rules: list[PermissionRule]):
        self._rules = rules

    def check(self, tool_name: str, input: dict, user: dict) -> PermissionResult:
        ctx = {"user": user}
        for rule in self._rules:
            if rule.tool_name == tool_name and rule.matcher(input, ctx):
                return PermissionResult(decision=rule.decision, reason=rule.reason)
        return PermissionResult(decision="allow")
