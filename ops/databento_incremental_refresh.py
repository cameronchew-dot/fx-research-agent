#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import databento as db

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fx_research_agent.cme_open_interest_state import build_state
from fx_research_agent.automation import refresh_approved_campaigns
from fx_research_agent.databento_continuous import build_product
from fx_research_agent.databento_incremental import (
    build_refresh_plan,
    submit_refresh_plan,
    write_receipt,
)
from fx_research_agent.databento_package import import_package
from fx_research_agent.market_data import register_manifest
from fx_research_agent.proposals import load_local_env
from fx_research_agent.notifications import (
    notify_gate_crossings,
    notify_new_campaign_episodes,
)
from fx_research_agent.storage import connect, database_process_lock


def _client(env_file: Path) -> db.Historical:
    load_local_env(env_file)
    key = os.environ.get("DATABENTO_API_KEY", "").strip()
    if not key:
        raise ValueError(f"DATABENTO_API_KEY is not set in {env_file}")
    return db.Historical(key)


def _register(connection, manifest_path: Path) -> dict[str, object]:
    return register_manifest(connection, manifest_path)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Manually price, submit, download, or ingest incremental CME FX packages"
    )
    parser.add_argument("--env-file", type=Path, default=ROOT / ".env")
    parser.add_argument(
        "--package-root", type=Path, default=ROOT / "data" / "external" / "databento"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    plan_parser = subparsers.add_parser("plan")
    plan_parser.add_argument("--product", choices=["6E", "6J", "6A"], default="6E")
    plan_parser.add_argument("--end", required=True, help="exclusive UTC end timestamp")
    plan_parser.add_argument("--price", action="store_true", help="query Databento cost without submitting")

    submit_parser = subparsers.add_parser("submit")
    submit_parser.add_argument("--product", choices=["6E", "6J", "6A"], default="6E")
    submit_parser.add_argument("--end", required=True, help="exclusive UTC end timestamp")
    submit_parser.add_argument("--max-total-cost-usd", type=float, required=True)
    submit_parser.add_argument("--submit", action="store_true", help="required explicit spending switch")
    submit_parser.add_argument(
        "--receipt-root", type=Path, default=ROOT / "data" / "requests" / "databento"
    )

    download_parser = subparsers.add_parser("download")
    download_parser.add_argument("job_ids", nargs="+")
    download_parser.add_argument("--output-dir", type=Path, required=True)

    ingest_parser = subparsers.add_parser("ingest")
    ingest_parser.add_argument("source_dirs", nargs="+", type=Path)
    ingest_parser.add_argument("--product", choices=["6E", "6J", "6A"], default="6E")
    ingest_parser.add_argument(
        "--continuous-root", type=Path, default=ROOT / "data" / "derived" / "databento_continuous"
    )
    ingest_parser.add_argument(
        "--open-interest-root", type=Path, default=ROOT / "data" / "derived" / "cme_open_interest_state"
    )
    ingest_parser.add_argument("--db", type=Path, default=ROOT / "data" / "fx_research_agent.sqlite3")
    ingest_parser.add_argument(
        "--skip-campaign-refresh",
        action="store_true",
        help="rebuild data without reconciling approved campaigns",
    )

    args = parser.parse_args()
    if args.command == "plan":
        client = _client(args.env_file) if args.price else None
        result = build_refresh_plan(args.package_root, args.product, args.end, client=client)
    elif args.command == "submit":
        if not args.submit:
            raise ValueError("submission refused: pass --submit after reviewing the priced plan")
        client = _client(args.env_file)
        plan = build_refresh_plan(args.package_root, args.product, args.end, client=client)
        result = submit_refresh_plan(
            client, plan, max_total_cost_usd=args.max_total_cost_usd
        )
        result["receipt_path"] = str(write_receipt(result, args.receipt_root))
    elif args.command == "download":
        client = _client(args.env_file)
        args.output_dir.mkdir(parents=True, exist_ok=True)
        downloads = {}
        for job_id in args.job_ids:
            job_dir = args.output_dir / job_id
            job_dir.mkdir(parents=True, exist_ok=True)
            downloads[job_id] = [
                str(path) for path in client.batch.download(job_id, job_dir)
            ]
        result = {"downloads": downloads}
    else:
        imports = [import_package(path, args.package_root) for path in args.source_dirs]
        with database_process_lock(args.db):
            connection = connect(args.db)
            try:
                source_registrations = [
                    _register(connection, Path(item["manifest_path"])) for item in imports
                ]
                continuous = build_product(args.package_root, args.continuous_root, args.product)
                continuous["registration"] = _register(
                    connection, Path(continuous["manifest_path"])
                )
                open_interest = build_state(
                    Path(continuous["manifest_path"]), args.open_interest_root
                )
                open_interest["registration"] = _register(
                    connection, Path(open_interest["manifest_path"])
                )
                campaign_refresh = None
                notifications = []
                if not args.skip_campaign_refresh:
                    campaign_refresh = refresh_approved_campaigns(
                        connection,
                        ROOT / "data" / "evidence_inbox",
                        market_inbox=ROOT / "data" / "inbox",
                        trigger="MANUAL",
                    )
                    notifications.extend(
                        notify_new_campaign_episodes(connection, campaign_refresh)
                    )
                    notifications.extend(
                        notify_gate_crossings(connection, campaign_refresh)
                    )
            finally:
                connection.close()
        result = {
            "status": "INGESTED_AND_REBUILT",
            "imports": imports,
            "source_registrations": source_registrations,
            "continuous": continuous,
            "open_interest": open_interest,
            "campaign_refresh": campaign_refresh,
            "notifications": notifications,
        }
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
