from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import pandas as pd

from .databento_incremental import DATASET, build_refresh_plan
from .notifications import notify_once
from .storage import payload_hash


SCHEMA = "DATABENTO_CME_FX_REFRESH_MONITOR_V1"
DEFAULT_PRODUCTS = ("6E", "6J", "6A")


def _utc_text(value: str | datetime | pd.Timestamp) -> str:
    stamp = pd.Timestamp(value)
    stamp = stamp.tz_localize("UTC") if stamp.tzinfo is None else stamp.tz_convert("UTC")
    return stamp.isoformat().replace("+00:00", "Z")


def provider_available_end(client: Any) -> str:
    dataset_range = client.metadata.get_dataset_range(dataset=DATASET)
    end = dataset_range.get("end")
    if not end:
        raise ValueError("Databento dataset range did not include an available end")
    return _utc_text(pd.Timestamp(end).floor("h"))


def build_refresh_monitor(
    client: Any,
    package_root: Path,
    *,
    products: Iterable[str] = DEFAULT_PRODUCTS,
    requested_end_utc: str | None = None,
    checked_at_utc: str | None = None,
) -> dict[str, Any]:
    checked_at = checked_at_utc or datetime.now(timezone.utc).isoformat().replace(
        "+00:00", "Z"
    )
    requested_end = requested_end_utc or provider_available_end(client)
    plans = [
        build_refresh_plan(package_root, product, requested_end, client=client)
        for product in products
    ]
    required_jobs = sum(int(plan["required_job_count"]) for plan in plans)
    total = sum(float(plan["estimated_total_cost_usd"] or 0.0) for plan in plans)
    return {
        "schema": SCHEMA,
        "status": "REFRESH_AVAILABLE" if required_jobs else "CURRENT",
        "checked_at_utc": _utc_text(checked_at),
        "requested_end_utc": _utc_text(requested_end),
        "products": plans,
        "required_job_count": required_jobs,
        "estimated_total_cost_usd": round(total, 6),
        "authority": {
            "manual_submission_only": True,
            "automatic_spending": False,
            "execution_authority": False,
        },
    }


def notify_refresh_monitor(connection, report: dict[str, Any]) -> dict[str, Any]:
    if report.get("status") != "REFRESH_AVAILABLE":
        return {"status": "QUIET_NO_REFRESH_REQUIRED"}
    products = [
        str(plan["product"])
        for plan in report.get("products", [])
        if int(plan.get("required_job_count") or 0) > 0
    ]
    subject = payload_hash(
        {
            "requested_end_utc": report.get("requested_end_utc"),
            "products": products,
            "required_job_count": report.get("required_job_count"),
        }
    )[:20]
    return notify_once(
        connection,
        event_type="DATABENTO_REFRESH_AVAILABLE",
        subject_id=subject,
        message=(
            "FX Research: CME refresh available\n"
            f"Through: {report.get('requested_end_utc')}\n"
            f"Products: {', '.join(products)}\n"
            f"Jobs: {report.get('required_job_count')}\n"
            f"Estimated total: ${float(report.get('estimated_total_cost_usd') or 0.0):.2f}\n"
            "No purchase made. Manual approval required."
        ),
    )


def notify_refresh_failure(connection, error: Exception) -> dict[str, Any]:
    detail = str(error)
    return notify_once(
        connection,
        event_type="DATABENTO_REFRESH_CHECK_FAILED",
        subject_id=payload_hash(detail)[:20],
        message=(
            "FX Research: CME refresh check failed\n"
            f"Error: {detail[:500]}\n"
            "No purchase was attempted."
        ),
    )
