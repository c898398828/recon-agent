import pytest
from recon_agent.pipeline.nodes.load import load
from recon_agent.pipeline.state import ReconState
from recon_agent.shared.models import TriggerInfo


@pytest.mark.asyncio
async def test_load_happy_path():
    s = ReconState(
        batch_id="b1",
        trigger=TriggerInfo(
            type="api", user="t", reason="",
            csv_biz_path="tests/pipeline/data/biz_ok.csv",
            csv_fin_path="tests/pipeline/data/fin_ok.csv",
        ),
    )
    s2 = await load(s)
    assert s2.error is None
    assert s2.biz_events.height == 2
    assert s2.fin_entries.height == 2


@pytest.mark.asyncio
async def test_load_bad_schema_returns_error():
    s = ReconState(
        batch_id="b1",
        trigger=TriggerInfo(
            type="api", user="t", reason="",
            csv_biz_path="tests/pipeline/data/biz_bad_schema.csv",
            csv_fin_path="tests/pipeline/data/fin_ok.csv",
        ),
    )
    s2 = await load(s)
    assert s2.error is not None
    assert s2.error.node == "load"
    assert "schema" in s2.error.message.lower()
