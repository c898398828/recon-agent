import polars as pl
from recon_agent.pipeline.state import ReconState
from recon_agent.shared.models import TriggerInfo


def test_state_replace_returns_new_instance():
    s1 = ReconState(
        batch_id="b1",
        trigger=TriggerInfo(type="api", user="alice", reason="t"),
    )
    s2 = s1.replace(biz_events=pl.DataFrame({"x": [1]}))
    assert s1 is not s2
    assert s1.biz_events is None
    assert s2.biz_events.height == 1
