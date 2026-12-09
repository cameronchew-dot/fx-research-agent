from __future__ import annotations

import csv
import hashlib
import io
import json
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any


SOURCE_URL = "https://www8.cao.go.jp/chosei/shukujitsu/syukujitsu.csv"


def parse_cabinet_holidays(payload: bytes) -> list[dict[str, str]]:
    text = payload.decode("cp932")
    reader = csv.reader(io.StringIO(text))
    next(reader, None)
    rows = []
    for row in reader:
        if not row or not row[0].strip():
            continue
        day = datetime.strptime(row[0].strip(), "%Y/%m/%d").date().isoformat()
        rows.append({"date": day, "name": row[1].strip() if len(row) > 1 else ""})
    return rows


def extract_calendar(output_dir: Path) -> Path:
    with urllib.request.urlopen(SOURCE_URL, timeout=30) as response:
        source = response.read()
    calendar = {
        "schema": "JAPAN_BANK_HOLIDAY_CALENDAR_V1",
        "source": "JAPAN_CABINET_OFFICE",
        "source_url": SOURCE_URL,
        "source_sha256": hashlib.sha256(source).hexdigest(),
        "national_holidays": parse_cabinet_holidays(source),
        "additional_bank_closures": ["12-31", "01-02", "01-03"],
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(calendar, indent=2, sort_keys=True) + "\n").encode()
    data_path = output_dir / "holidays.json"
    data_path.write_bytes(payload)
    manifest = {
        "schema": "JAPAN_BANK_HOLIDAY_CALENDAR_MANIFEST_V1",
        "data_file": data_path.name,
        "data_sha256": hashlib.sha256(payload).hexdigest(),
        "national_holiday_count": len(calendar["national_holidays"]),
        "source": calendar["source"],
        "source_url": SOURCE_URL,
    }
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return manifest_path


def load_calendar(manifest_path: Path) -> tuple[dict[str, Any], set[str]]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema") != "JAPAN_BANK_HOLIDAY_CALENDAR_MANIFEST_V1":
        raise ValueError("unsupported Japan holiday manifest")
    path = manifest_path.parent / str(manifest.get("data_file") or "")
    payload = path.read_bytes()
    if hashlib.sha256(payload).hexdigest() != manifest.get("data_sha256"):
        raise ValueError("Japan holiday calendar hash mismatch")
    calendar = json.loads(payload)
    if calendar.get("schema") != "JAPAN_BANK_HOLIDAY_CALENDAR_V1":
        raise ValueError("unsupported Japan holiday calendar")
    return manifest, {str(row["date"]) for row in calendar["national_holidays"]}


def is_bank_business_day(day: Any, national_holidays: set[str]) -> bool:
    return (
        day.weekday() < 5
        and day.isoformat() not in national_holidays
        and day.strftime("%m-%d") not in {"12-31", "01-02", "01-03"}
    )
