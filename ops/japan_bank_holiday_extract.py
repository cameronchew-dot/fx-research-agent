#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fx_research_agent.japan_holiday_calendar import extract_calendar  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "data" / "external" / "japan_bank_holidays_v1",
    )
    args = parser.parse_args()
    print(extract_calendar(args.output_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
