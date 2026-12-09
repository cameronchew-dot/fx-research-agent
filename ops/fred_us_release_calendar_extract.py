#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fx_research_agent.fred_release_calendar import (  # noqa: E402
    build_calendar,
    configured_api_key,
    write_calendar,
)
from fx_research_agent.proposals import load_local_env  # noqa: E402


FAMILIES = [
    {"release_id": 9, "release_name": "Advance Monthly Sales for Retail and Food Services"},
    {"release_id": 10, "release_name": "Consumer Price Index"},
    {"release_id": 46, "release_name": "Producer Price Index"},
    {"release_id": 50, "release_name": "Employment Situation"},
    {"release_id": 53, "release_name": "Gross Domestic Product"},
    {"release_id": 54, "release_name": "Personal Income and Outlays"},
]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "data" / "external" / "fred_us_releases_v1",
    )
    parser.add_argument("--env-file", type=Path)
    args = parser.parse_args()
    if args.env_file:
        load_local_env(args.env_file)
    elif not os.getenv("FRED_API_KEY"):
        runtime_root = Path(os.getenv("FX_RESEARCH_RUNTIME_ROOT", str(ROOT.parent)))
        load_local_env(runtime_root / "eur_bot" / ".env")
    calendar = build_calendar(FAMILIES, api_key=configured_api_key())
    manifest = write_calendar(args.output_dir, calendar)
    print(manifest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
