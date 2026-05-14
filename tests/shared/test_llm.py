import pytest
from recon_agent.shared.llm import LLMClient, FakeLLMClient, get_llm


@pytest.mark.asyncio
async def test_fake_llm_returns_canned():
    fake = FakeLLMClient(responses=[{"text": "hello"}])
    r = await fake.complete_json([{"role": "user", "content": "x"}], schema={})
    assert r == {"text": "hello"}


def test_get_llm_returns_fake_when_stub(monkeypatch):
    monkeypatch.setenv("LLM_STUB", "true")
    # 重新载入 settings
    from importlib import reload
    from recon_agent.shared import config, llm
    reload(config); reload(llm)
    assert isinstance(llm.get_llm(), llm.FakeLLMClient)
