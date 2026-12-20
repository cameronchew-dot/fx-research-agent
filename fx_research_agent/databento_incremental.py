from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from .databento_continuous import discover_packages, validate_package_coverage


SCHEMA = "DATABENTO_CME_FX_INCREMENTAL_REFRESH_V1"
DATASET = "GLBX.MDP3"
CATEGORY_ORDER = ("bars", "statistics", "definition")


def _utc_text(value: str | pd.Timestamp) -> str:
    stamp = pd.Timestamp(value)
    stamp = stamp.tz_localize("UTC") if stamp.tzinfo is None else stamp.tz_convert("UTC")
    return stamp.isoformat().replace("+00:00", "Z")


def build_refresh_plan(
    package_root: Path,
    product: str,
    end_utc: str,
    *,
    client: Any | None = None,
) -> dict[str, Any]:
    packages = discover_packages(package_root, product)
    coverage = validate_package_coverage(packages)
    requested_end = pd.Timestamp(_utc_text(end_utc))
    jobs: list[dict[str, Any]] = []
    for category in CATEGORY_ORDER:
        references = packages[category]
        start_text = _utc_text(coverage[category]["window_end_utc"])
        start = pd.Timestamp(start_text)
        schema = references[-1].source_schema
        needed = requested_end > start
        cost: float | None = None
        if needed and client is not None:
            cost = float(client.metadata.get_cost(
                dataset=DATASET,
                start=start_text,
                end=_utc_text(requested_end),
                symbols=f"{product}.FUT",
                schema=schema,
                stype_in="parent",
            ))
        jobs.append({
            "category": category,
            "schema": schema,
            "symbol": f"{product}.FUT",
            "start_utc": start_text,
            "end_utc": _utc_text(requested_end),
            "required": needed,
            "estimated_cost_usd": cost,
        })
    priced = [item for item in jobs if item["required"]]
    costs_available = all(item["estimated_cost_usd"] is not None for item in priced)
    total = sum(float(item["estimated_cost_usd"]) for item in priced) if costs_available else None
    return {
        "schema": SCHEMA,
        "dataset": DATASET,
        "product": product,
        "requested_end_utc": _utc_text(requested_end),
        "source_package_root": str(package_root),
        "jobs": jobs,
        "required_job_count": len(priced),
        "cost_status": "PRICED" if costs_available else "API_KEY_REQUIRED",
        "estimated_total_cost_usd": total,
        "authority": {
            "manual_submission_only": True,
            "automatic_spending": False,
            "research_context_only": True,
            "execution_authority": False,
        },
    }


def submit_refresh_plan(
    client: Any,
    plan: dict[str, Any],
    *,
    max_total_cost_usd: float,
) -> dict[str, Any]:
    if plan.get("schema") != SCHEMA:
        raise ValueError("unsupported Databento refresh plan")
    total = plan.get("estimated_total_cost_usd")
    if total is None:
        raise ValueError("refresh plan must be priced immediately before submission")
    if float(total) > float(max_total_cost_usd):
        raise ValueError(
            f"estimated cost ${float(total):.2f} exceeds explicit cap ${max_total_cost_usd:.2f}"
        )
    submitted: list[dict[str, Any]] = []
    for job in plan["jobs"]:
        if not job["required"]:
            continue
        response = client.batch.submit_job(
            dataset=plan["dataset"],
            symbols=job["symbol"],
            schema=job["schema"],
            start=job["start_utc"],
            end=job["end_utc"],
            encoding="dbn",
            compression="zstd",
            map_symbols=False,
            split_duration="month",
            delivery="download",
            stype_in="parent",
            stype_out="instrument_id",
        )
        submitted.append({
            "category": job["category"],
            "schema": job["schema"],
            "estimated_cost_usd": job["estimated_cost_usd"],
            "provider_response": response,
        })
    return {
        "schema": SCHEMA,
        "status": "SUBMITTED",
        "submitted_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "approved_cost_cap_usd": float(max_total_cost_usd),
        "estimated_total_cost_usd": float(total),
        "plan": plan,
        "submitted_jobs": submitted,
    }


def write_receipt(receipt: dict[str, Any], output_root: Path) -> Path:
    canonical = json.dumps(receipt, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:20].upper()
    output_root.mkdir(parents=True, exist_ok=True)
    path = output_root / f"databento-refresh-{digest}.json"
    payload = json.dumps(receipt, indent=2, sort_keys=True) + "\n"
    if path.exists() and path.read_text(encoding="utf-8") != payload:
        raise ValueError(f"conflicting immutable refresh receipt: {path}")
    path.write_text(payload, encoding="utf-8")
    return path
