from recon_agent.shared.config import Settings


def test_settings_loads_from_env(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://x")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setenv("LLM_STUB", "true")
    s = Settings()
    assert s.database_url == "postgresql://x"
    assert s.llm_stub is True
    assert s.tolerance == 0.02
