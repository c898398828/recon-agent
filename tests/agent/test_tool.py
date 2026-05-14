import pytest
from recon_agent.agent.tool import Tool, ToolRegistry


class EchoTool(Tool):
    name = "echo"
    description = "echo input"
    input_schema = {
        "type": "object",
        "properties": {"msg": {"type": "string"}},
        "required": ["msg"],
    }
    permission_level = "L0"

    async def call(self, input: dict, session) -> dict:
        return {"echo": input["msg"]}


@pytest.mark.asyncio
async def test_tool_registry_find_by_name():
    reg = ToolRegistry([EchoTool()])
    t = reg.find("echo")
    assert t is not None
    r = await t.call({"msg": "hi"}, session=None)
    assert r == {"echo": "hi"}


def test_tool_registry_find_missing():
    reg = ToolRegistry([EchoTool()])
    assert reg.find("nope") is None


def test_tool_registry_to_anthropic_schema():
    reg = ToolRegistry([EchoTool()])
    schemas = reg.to_anthropic_schema()
    assert schemas[0]["name"] == "echo"
    assert schemas[0]["input_schema"]["required"] == ["msg"]
