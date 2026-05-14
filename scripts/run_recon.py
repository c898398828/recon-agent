"""Run a one-off reconciliation pipeline against CSV input.

Usage:
    py scripts/run_recon.py [biz_csv] [fin_csv]

Defaults to data/samples/biz_events.csv and data/samples/fin_entries.csv.
"""
import asyncio
import sys
from collections import Counter
from datetime import datetime, timezone

from recon_agent.pipeline.graph import run_pipeline
from recon_agent.pipeline.state import ReconState
from recon_agent.shared.models import TriggerInfo


async def main() -> None:
    biz_path = sys.argv[1] if len(sys.argv) > 1 else "data/samples/biz_events.csv"
    fin_path = sys.argv[2] if len(sys.argv) > 2 else "data/samples/fin_entries.csv"

    batch_id = f"demo-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}"
    state = ReconState(
        batch_id=batch_id,
        trigger=TriggerInfo(
            type="api", user="demo", reason="manual run",
            csv_biz_path=biz_path,
            csv_fin_path=fin_path,
        ),
    )

    final = await run_pipeline(state)

    if final.error is not None:
        print(f"FAILED at {final.error.node}: {final.error.message}")
        sys.exit(1)

    counts = Counter(c.type.value for c in final.classified)
    print(f"OK batch_id={batch_id}")
    print(f"  matches={len(final.matches)}")
    print(f"  classified diffs={len(final.classified)}")
    print(f"  by_type={dict(counts)}")


if __name__ == "__main__":
    asyncio.run(main())
