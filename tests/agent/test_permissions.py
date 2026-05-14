from decimal import Decimal
from recon_agent.agent.permissions import (
    PermissionEngine, PermissionRule, PermissionResult,
)


def test_allow_by_default():
    eng = PermissionEngine(rules=[])
    r = eng.check("any_tool", {}, user={"id": "alice", "role": "accountant"})
    assert r.decision == "allow"


def test_ask_when_rule_matches():
    rules = [PermissionRule(
        tool_name="confirm_diff",
        matcher=lambda inp, ctx: Decimal(str(inp.get("amount", 0))) >= Decimal("10000"),
        decision="ask", reason="big amount",
    )]
    eng = PermissionEngine(rules=rules)
    r = eng.check("confirm_diff", {"amount": "20000"}, user={"id": "alice", "role": "accountant"})
    assert r.decision == "ask"
    assert "big amount" in r.reason


def test_allow_when_rule_misses():
    rules = [PermissionRule(
        tool_name="confirm_diff",
        matcher=lambda inp, ctx: Decimal(str(inp.get("amount", 0))) >= Decimal("10000"),
        decision="ask", reason="big amount",
    )]
    eng = PermissionEngine(rules=rules)
    r = eng.check("confirm_diff", {"amount": "5000"}, user={"id": "alice", "role": "accountant"})
    assert r.decision == "allow"
