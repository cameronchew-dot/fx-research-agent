#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fx_research_agent.cme_open_interest_state import build_state
from fx_research_agent.market_data import register_manifest
from fx_research_agent.storage import connect


def main() -> int:
    parser = argparse.ArgumentParser(description="Build causal daily CME FX open-interest states")
    parser.add_argument("source_manifest", type=Path)
    parser.add_argument("--output-root", type=Path, default=ROOT / "data" / "derived" / "cme_open_interest_state")
    parser.add_argument("--register", action="store_true")
    parser.add_argument("--db", type=Path, default=ROOT / "data" / "fx_research_agent.sqlite3")
    args = parser.parse_args()
    result = build_state(args.source_manifest, args.output_root)
    if args.register:
        connection = connect(args.db)
        try:
            result["registration"] = register_manifest(connection, Path(result["manifest_path"]))
        finally:
            connection.close()
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
