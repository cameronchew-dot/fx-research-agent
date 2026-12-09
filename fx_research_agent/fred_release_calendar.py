from __future__ import annotations

import hashlib
import json
import os
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, time
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


SCHEMA = "FX_SCHEDULED_RELEASE_CALENDAR_V1"


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def fred_release_dates(release_id: int, api_key: str) -> list[str]:
    query = urllib.parse.urlencode(
        {
            "release_id": release_id,
            "api_key": api_key,
            "file_type": "json",
            "limit": 10000,
            "sort_order": "asc",
        }
    )
    with urllib.request.urlopen(
        f"https://api.stlouisfed.org/fred/release/dates?{query}", timeout=30
    ) as response:
        payload = json.load(response)
    return [str(row["date"]) for row in payload.get("release_dates") or []]


def group_release_dates(
    rows: list[dict[str, Any]],
    *,
    timezone_name: str,
    local_time: str,
) -> list[dict[str, Any]]:
    zone = ZoneInfo(timezone_name)
    hour, minute = [int(part) for part in local_time.split(":")]
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[str(row["date"])].append(row)
    events = []
    for day in sorted(grouped):
        local = datetime.combine(
            datetime.fromisoformat(day).date(), time(hour, minute), zone
        )
        releases = sorted(grouped[day], key=lambda row: int(row["release_id"]))
        events.append(
            {
                "scheduled_at_utc": local.astimezone(ZoneInfo("UTC"))
                .isoformat()
                .replace("+00:00", "Z"),
                "release_ids": [int(row["release_id"]) for row in releases],
                "release_names": [str(row["release_name"]) for row in releases],
            }
        )
    return events


def build_calendar(
    release_families: list[dict[str, Any]],
    *,
    api_key: str,
    timezone_name: str = "America/New_York",
    local_time: str = "08:30",
) -> dict[str, Any]:
    rows = []
    for family in release_families:
        for day in fred_release_dates(int(family["release_id"]), api_key):
            rows.append(
                {
                    "date": day,
                    "release_id": int(family["release_id"]),
                    "release_name": str(family["release_name"]),
                }
            )
    return {
        "schema": SCHEMA,
        "source": "FRED_RELEASE_DATES",
        "source_url": "https://api.stlouisfed.org/fred/release/dates",
        "timezone": timezone_name,
        "scheduled_local_time": local_time,
        "release_families": release_families,
        "events": group_release_dates(
            rows, timezone_name=timezone_name, local_time=local_time
        ),
    }


def write_calendar(output_dir: Path, calendar: dict[str, Any]) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(calendar, indent=2, sort_keys=True) + "\n").encode()
    data_path = output_dir / "events.json"
    data_path.write_bytes(payload)
    manifest = {
        "schema": "FX_SCHEDULED_RELEASE_CALENDAR_MANIFEST_V1",
        "calendar_schema": SCHEMA,
        "data_file": data_path.name,
        "data_sha256": sha256_bytes(payload),
        "event_count": len(calendar["events"]),
        "source": calendar["source"],
        "release_ids": [
            int(row["release_id"]) for row in calendar["release_families"]
        ],
    }
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return manifest_path


def configured_api_key() -> str:
    value = os.getenv("FRED_API_KEY")
    if not value:
        raise ValueError("FRED_API_KEY is required")
    return value
