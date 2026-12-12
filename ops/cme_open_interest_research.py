#!/usr/bin/env python3
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fx_research_agent.cme_open_interest_research import evaluate


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the frozen 6E price/open-interest research protocol")
    parser.add_argument("--campaign", type=Path, default=ROOT / "config/campaigns/eur_cme_price_open_interest_state_v1.json")
    parser.add_argument("--protocol", type=Path, default=ROOT / "config/cme_price_open_interest_evaluation_protocol_v1.json")
    parser.add_argument("--output", type=Path, default=ROOT / "data/results/eur_cme_price_open_interest_state_v1.json")
    parser.add_argument("--events", type=Path, default=ROOT / "data/results/eur_cme_price_open_interest_state_v1.events.json.gz")
    args = parser.parse_args()
    result = evaluate(ROOT, args.campaign, args.protocol)
    events = result.pop("events")
    args.events.parent.mkdir(parents=True, exist_ok=True)
    with args.events.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as handle:
            handle.write((json.dumps(events, sort_keys=True, separators=(",", ":")) + "\n").encode())
    result["provenance"] = {
        "campaign_sha256": hashlib.sha256(args.campaign.read_bytes()).hexdigest(),
        "protocol_sha256": hashlib.sha256(args.protocol.read_bytes()).hexdigest(),
        "event_ledger": str(args.events.relative_to(ROOT)),
        "event_ledger_sha256": hashlib.sha256(args.events.read_bytes()).hexdigest(),
    }
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
