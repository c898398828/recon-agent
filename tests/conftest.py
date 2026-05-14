import pytest


@pytest.fixture(autouse=True)
async def _dispose_engine_per_test():
    """Dispose the async engine after each test to avoid stale connections
    across pytest-asyncio's per-test event loops on Windows ProactorEventLoop.
    """
    yield
    from recon_agent.shared.db import engine
    await engine.dispose()
