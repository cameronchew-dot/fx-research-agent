#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

import databento as db

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fx_research_agent.databento_monitor import (  # noqa: E402
    build_refresh_monitor,
    notify_refresh_failure,
    notify_refresh_monitor,
)
from fx_research_agent.proposals import load_local_env  # noqa: E402
from fx_research_agent.storage import connect, database_process_lock  # noqa: E402


def write_json_atomic(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, delete=False
    ) as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")
        temporary = Path(handle.name)
    temporary.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Price the CME FX refresh gap without submitting a purchase"
    )
    parser.add_argument("--env-file", type=Path, default=ROOT / ".env")
    parser.add_argument(
        "--package-root", type=Path, default=ROOT / "data" / "external" / "databento"
    )
    parser.add_argument(
        "--db", type=Path, default=ROOT / "data" / "fx_research_agent.sqlite3"
    )
    parser.add_argument(
        "--status-file",
        type=Path,
        default=ROOT / "data" / "databento_refresh_monitor_status.json",
    )
    parser.add_argument("--end", help="optional exclusive UTC end override")
    parser.add_argument("--notify", action="store_true")
    args = parser.parse_args()

    load_local_env(args.env_file)
    key = os.environ.get("DATABENTO_API_KEY", "").strip()
    if not key:
        raise ValueError(f"DATABENTO_API_KEY is not set in {args.env_file}")

    with database_process_lock(args.db):
        connection = connect(args.db)
        try:
            try:
                report = build_refresh_monitor(
                    db.Historical(key),
                    args.package_root,
                    requested_end_utc=args.end,
                )
                if args.notify:
                    report["notification"] = notify_refresh_monitor(connection, report)
            except Exception as exc:
                report = {
                    "schema": "DATABENTO_CME_FX_REFRESH_MONITOR_V1",
                    "status": "ERROR",
                    "error": str(exc),
                    "authority": {
                        "manual_submission_only": True,
                        "automatic_spending": False,
                    },
                }
                if args.notify:
                    report["notification"] = notify_refresh_failure(connection, exc)
                write_json_atomic(args.status_file, report)
                print(json.dumps(report, indent=2, sort_keys=True))
                return 1
        finally:
            connection.close()

    write_json_atomic(args.status_file, report)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
