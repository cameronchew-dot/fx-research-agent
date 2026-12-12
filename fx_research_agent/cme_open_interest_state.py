from __future__ import annotations

import hashlib
import json
import tempfile
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from .market_data import validate_manifest


SCHEMA = "CME_FX_CAUSAL_OPEN_INTEREST_STATE_V1"
DATA_CLASS = "CME_FX_CAUSAL_DAILY_OPEN_INTEREST_STATE"
CHICAGO = ZoneInfo("America/Chicago")
ALGORITHM_SPEC = {
    "algorithm_version": SCHEMA,
    "information_cutoff": "STRICTLY_BEFORE_TARGET_SESSION_OPEN",
    "session_timezone": "America/Chicago",
    "session_start_local": "17:00:00",
    "contract_selection": "CAUSAL_CONTINUOUS_SELECTED_CONTRACT",
    "comparison": "LATEST_TWO_DISTINCT_REFERENCE_DATES_FOR_SAME_SELECTED_CONTRACT",
    "update_policy": "LATEST_AVAILABLE_UPDATE_PER_REFERENCE_DATE_BEFORE_CUTOFF",
}

STATE_SCHEMA = pa.schema([
    ("product", pa.string()),
    ("entry_session_date", pa.date32()),
    ("entry_session_open_utc", pa.timestamp("ns", tz="UTC")),
    ("signal_session_date", pa.date32()),
    ("selected_symbol", pa.string()),
    ("current_reference_time_utc", pa.timestamp("ns", tz="UTC")),
    ("previous_reference_time_utc", pa.timestamp("ns", tz="UTC")),
    ("current_available_at_utc", pa.timestamp("ns", tz="UTC")),
    ("previous_available_at_utc", pa.timestamp("ns", tz="UTC")),
    ("current_open_interest", pa.float64()),
    ("previous_open_interest", pa.float64()),
    ("open_interest_change", pa.float64()),
    ("absolute_open_interest_change", pa.float64()),
    ("current_age_calendar_days", pa.int16()),
])


def _canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def session_open_utc(session_date: date) -> pd.Timestamp:
    local = datetime.combine(session_date - timedelta(days=1), time(17), tzinfo=CHICAGO)
    return pd.Timestamp(local.astimezone(timezone.utc))


def derive_daily_state(schedule: pd.DataFrame, statistics: pd.DataFrame, product: str) -> pd.DataFrame:
    stats = statistics.copy()
    stats["available_at_utc"] = pd.to_datetime(stats["available_at_utc"], utc=True)
    stats["reference_time_utc"] = pd.to_datetime(stats["reference_time_utc"], utc=True)
    stats["quantity"] = pd.to_numeric(stats["quantity"], errors="coerce")
    stats = stats[
        stats["quantity"].notna()
        & stats["reference_time_utc"].notna()
        & stats["source_symbol"].notna()
    ].copy()
    rows: list[dict[str, Any]] = []
    by_symbol = {symbol: frame.sort_values(["available_at_utc", "reference_time_utc"])
                 for symbol, frame in stats.groupby("source_symbol", sort=False)}
    for item in schedule.sort_values("session_date").itertuples(index=False):
        session_date = item.session_date
        symbol = str(item.selected_symbol or "")
        source = by_symbol.get(symbol)
        if not symbol or source is None:
            continue
        cutoff = session_open_utc(session_date)
        eligible = source[
            (source["available_at_utc"] < cutoff)
            & (source["reference_time_utc"].dt.date < session_date)
        ]
        if eligible.empty:
            continue
        latest_updates = (
            eligible.sort_values(["reference_time_utc", "available_at_utc"])
            .groupby("reference_time_utc", as_index=False, sort=True)
            .tail(1)
            .sort_values("reference_time_utc")
        )
        if len(latest_updates) < 2:
            continue
        previous, current = latest_updates.iloc[-2], latest_updates.iloc[-1]
        change = float(current["quantity"] - previous["quantity"])
        rows.append({
            "product": product,
            "entry_session_date": session_date,
            "entry_session_open_utc": cutoff,
            "signal_session_date": item.selected_from_session,
            "selected_symbol": symbol,
            "current_reference_time_utc": current["reference_time_utc"],
            "previous_reference_time_utc": previous["reference_time_utc"],
            "current_available_at_utc": current["available_at_utc"],
            "previous_available_at_utc": previous["available_at_utc"],
            "current_open_interest": float(current["quantity"]),
            "previous_open_interest": float(previous["quantity"]),
            "open_interest_change": change,
            "absolute_open_interest_change": abs(change),
            "current_age_calendar_days": (session_date - current["reference_time_utc"].date()).days,
        })
    return pd.DataFrame(rows, columns=[field.name for field in STATE_SCHEMA])


def build_state(source_manifest_path: Path, output_root: Path) -> dict[str, Any]:
    source_manifest = validate_manifest(source_manifest_path)
    source_payload_path = source_manifest_path.parent / source_manifest["payload_path"]
    source_payload = json.loads(source_payload_path.read_text(encoding="utf-8"))
    if source_payload.get("schema") != "CME_FX_CAUSAL_CONTINUOUS_V1":
        raise ValueError("open-interest state requires a causal continuous source package")
    product = str(source_payload["canonical_product"])
    outputs = {item["data_class"]: item for item in source_payload["outputs"]}
    schedule_path = source_manifest_path.parent / outputs["CME_FX_ROLL_SCHEDULE"]["path"]
    statistics_path = source_manifest_path.parent / outputs["CME_FX_CANONICAL_STATISTICS"]["path"]
    identity = {
        "algorithm_spec": ALGORITHM_SPEC,
        "source_manifest_id": source_manifest["manifest_id"],
        "source_manifest_sha256": _sha256(source_manifest_path),
    }
    build_id = hashlib.sha256(_canonical_json(identity).encode()).hexdigest()[:20].upper()
    final_dir = output_root / product / build_id
    final_manifest = final_dir / f"{product.lower()}.causal-open-interest-state.market.manifest.json"
    if final_dir.exists():
        validate_manifest(final_manifest)
        return {"status": "UNCHANGED", "product": product, "build_id": build_id,
                "manifest_path": str(final_manifest)}

    schedule = pd.read_parquet(schedule_path)
    statistics = pd.read_parquet(
        statistics_path,
        columns=["available_at_utc", "reference_time_utc", "source_symbol", "quantity", "normalized_stat_type"],
        filters=[("normalized_stat_type", "=", 9)],
    )
    state = derive_daily_state(schedule, statistics, product)
    if state.empty:
        raise ValueError("no causal daily open-interest states could be derived")
    if not (state["current_available_at_utc"] < state["entry_session_open_utc"]).all():
        raise ValueError("derived open-interest state violates its information cutoff")

    final_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f".{build_id}.", dir=final_dir.parent) as temp_name:
        temp_dir = Path(temp_name)
        state_path = temp_dir / "causal_daily_open_interest_state.parquet"
        pq.write_table(pa.Table.from_pandas(state, schema=STATE_SCHEMA, preserve_index=False), state_path,
                       compression="zstd", compression_level=9)
        output = {"data_class": DATA_CLASS, "path": state_path.name,
                  "size_bytes": state_path.stat().st_size, "sha256": _sha256(state_path),
                  "row_count": len(state)}
        payload = {
            "schema": SCHEMA,
            "build_id": build_id,
            "canonical_product": product,
            "algorithm_spec": ALGORITHM_SPEC,
            "source_manifest": identity,
            "window_start_utc": source_manifest["window_start_utc"],
            "window_end_utc": source_manifest["window_end_utc"],
            "outputs": [output],
            "quality": {"information_cutoff_violations": 0, "row_count": len(state)},
            "authority": {"research_context_only": True, "automatic_campaign_approval": False,
                          "automatic_signal_activation": False, "execution_authority": False},
        }
        payload_path = temp_dir / f"{product.lower()}.causal-open-interest-state.payload.json"
        payload_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        manifest = {
            "manifest_id": f"CME_FX_CAUSAL_OI_{product}_{build_id}",
            "schema": "FX_MARKET_DATA_EXPORT_V1",
            "created_at_utc": source_manifest["window_end_utc"],
            "source_system": "DATABENTO_CAUSAL_OPEN_INTEREST_STATE_BUILDER",
            "instrument": product,
            "window_start_utc": source_manifest["window_start_utc"],
            "window_end_utc": source_manifest["window_end_utc"],
            "payload_sha256": _sha256(payload_path),
            "payload_path": payload_path.name,
            "freshness_status": "FRESH",
            "gap_status": "COMPLETE_WITH_DECLARED_EXCLUSIONS",
            "data_classes": [DATA_CLASS],
            "row_counts": {DATA_CLASS: len(state)},
            "provider_provenance": {"provider": "DATABENTO", "source_dataset": "GLBX.MDP3",
                                    "canonical_product": product, "derivation_algorithm": SCHEMA,
                                    "source_manifest_id": source_manifest["manifest_id"]},
        }
        manifest_path = temp_dir / final_manifest.name
        manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        validate_manifest(manifest_path)
        temp_dir.replace(final_dir)
    return {"status": "BUILT", "product": product, "build_id": build_id,
            "manifest_path": str(final_manifest), "row_count": len(state)}
