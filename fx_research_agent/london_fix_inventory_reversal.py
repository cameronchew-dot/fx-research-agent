from __future__ import annotations

import gzip
import hashlib
import json
import math
from collections import defaultdict
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo

import pyarrow.parquet as pq


SCHEMA = "EUR_DAILY_LONDON_FIX_INVENTORY_REVERSAL_REPORT_V1"
PIP = 0.0001


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected JSON object: {path}")
    return value


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_time(value: Any) -> datetime:
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)


def load_spot(manifest_path: Path):
    import pandas as pd

    manifest = read_json(manifest_path)
    if manifest.get("schema") != "EUR_LONDON_FIX_MARKET_EVIDENCE_V1" or manifest.get("authority") != "RESEARCH_ONLY_MARKET_DATA_NO_OUTCOMES":
        raise ValueError("unsupported London-fix market evidence")
    safety = manifest.get("safety") or {}
    if safety.get("outcomes_included") is not False or safety.get("account_state_included") is not False:
        raise ValueError("unsafe London-fix market evidence")
    data_path = manifest_path.parent / str(manifest.get("data_file") or "")
    if not data_path.is_file() or sha256(data_path) != manifest.get("data_sha256"):
        raise ValueError("London-fix market evidence hash mismatch")
    rows = []
    with gzip.open(data_path, "rt", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                rows.append(json.loads(line))
    if len(rows) != int((manifest.get("population") or {}).get("row_count") or -1):
        raise ValueError("London-fix row count mismatch")
    frame = pd.DataFrame(rows)
    frame["start"] = pd.to_datetime(frame["time_utc"], utc=True)
    frame["end"] = pd.to_datetime(frame["end_time_utc"], utc=True)
    return manifest, frame.set_index("start").sort_index()


def load_cme(cme_manifest_path: Path, first: datetime, last: datetime):
    manifest = read_json(cme_manifest_path)
    if manifest.get("schema") != "FX_MARKET_DATA_EXPORT_V1" or manifest.get("instrument") != "6E" or manifest.get("provider_provenance", {}).get("derivation_algorithm") != "CME_FX_CAUSAL_CONTINUOUS_V1":
        raise ValueError("unsupported causal CME evidence")
    path = cme_manifest_path.parent / "continuous_bars_1m.parquet"
    table = pq.read_table(path, columns=["event_time_utc", "adjusted_open", "adjusted_close", "volume"], filters=[("event_time_utc", ">=", first), ("event_time_utc", "<", last)])
    return manifest, table.to_pandas().set_index("event_time_utc").sort_index()


def frame_slice(frame: Any, start: datetime, end: datetime):
    left = frame.index.searchsorted(start, side="left")
    right = frame.index.searchsorted(end, side="left")
    return frame.iloc[left:right]


def london_boundary(local_date: Any, value: str, zone: ZoneInfo) -> datetime:
    hour, minute = [int(part) for part in value.split(":")]
    return datetime.combine(local_date, time(hour, minute), zone).astimezone(timezone.utc)


def gross_outcome(bars: Any, *, entry: float, direction: int, stop_pips: float, target_r: float, cost_pips: float) -> dict[str, Any]:
    stop = entry - direction * stop_pips * PIP
    target = entry + direction * stop_pips * target_r * PIP
    mfe, mae = 0.0, 0.0
    for _, bar in bars.iterrows():
        favorable = ((float(bar["high"]) - entry) / PIP if direction > 0 else (entry - float(bar["low"])) / PIP) / stop_pips
        adverse = ((entry - float(bar["low"])) / PIP if direction > 0 else (float(bar["high"]) - entry) / PIP) / stop_pips
        mfe, mae = max(mfe, favorable), max(mae, adverse)
        stop_hit = float(bar["low"]) <= stop if direction > 0 else float(bar["high"]) >= stop
        target_hit = float(bar["high"]) >= target if direction > 0 else float(bar["low"]) <= target
        if stop_hit:
            return {"net_r": -1.0 - cost_pips / stop_pips, "exit": "STOP", "mfe_r": mfe, "mae_r": mae}
        if target_hit:
            return {"net_r": target_r - cost_pips / stop_pips, "exit": "TARGET", "mfe_r": mfe, "mae_r": mae}
    if bars.empty:
        return {"net_r": None, "exit": "NO_BARS", "mfe_r": 0.0, "mae_r": 0.0}
    final = float(bars.iloc[-1]["close"])
    net = direction * (final - entry) / PIP / stop_pips - cost_pips / stop_pips
    return {"net_r": net, "exit": "HORIZON", "mfe_r": mfe, "mae_r": mae}


def build_events(spot: Any, cme: Any, contract: dict[str, Any]) -> list[dict[str, Any]]:
    zone = ZoneInfo(contract["population"]["timezone"])
    signal = contract["signal"]
    geometry = contract["execution_geometry"]
    local_dates = sorted(set(spot.index.tz_convert(zone).date))
    displacement_history: list[float] = []
    cme_volume_history: list[float] = []
    events = []
    for local_date in local_dates:
        if local_date.weekday() >= 5:
            continue
        pre_start = london_boundary(local_date, signal["pre_fix_window_local"][0], zone)
        fix = london_boundary(local_date, signal["pre_fix_window_local"][1], zone)
        confirm_end = london_boundary(local_date, signal["confirmation_window_local"][1], zone)
        pre = frame_slice(spot, pre_start, fix)
        cme_pre = frame_slice(cme, pre_start, fix)
        if len(pre) < 20 or cme_pre.empty:
            continue
        open_price = float(pre.iloc[0]["open"]); fix_close = float(pre.iloc[-1]["close"])
        displacement = (fix_close - open_price) / PIP
        cme_open = float(cme_pre["adjusted_open"].dropna().iloc[0]); cme_close = float(cme_pre["adjusted_close"].dropna().iloc[-1])
        cme_direction = 1 if cme_close > cme_open else -1 if cme_close < cme_open else 0
        cme_volume = float(cme_pre["volume"].fillna(0).sum())
        if len(displacement_history) >= int(signal["minimum_prior_london_days"]):
            spot_baseline = median(displacement_history[-20:])
            volume_baseline = median(cme_volume_history[-20:])
            threshold = max(float(signal["spot_displacement_minimum_pips"]), float(signal["spot_displacement_minimum_prior_20_median_multiple"]) * spot_baseline)
            direction = 1 if displacement > 0 else -1
            qualified = (
                abs(displacement) >= threshold
                and volume_baseline > 0
                and cme_volume / volume_baseline >= float(signal["cme_6e_volume_ratio_minimum"])
                and (not signal["cme_spot_direction_agreement_required"] or cme_direction == direction)
            )
            if qualified:
                confirmation = frame_slice(spot, fix, confirm_end)
                confirm_index = None
                for timestamp, bar in confirmation.iterrows():
                    body = (float(bar["close"]) - float(bar["open"])) / PIP
                    retracement = direction * (fix_close - float(bar["close"])) / max(abs(displacement) * PIP, 1e-12)
                    if direction * body <= -float(signal["confirmation_opposing_body_minimum_pips"]) and retracement >= float(signal["confirmation_minimum_retracement_fraction"]):
                        confirm_index = timestamp
                        break
                if confirm_index is not None:
                    location = spot.index.get_indexer([confirm_index])[0]
                    if location >= 0 and location + 1 < len(spot):
                        entry_index = location + 1
                        entry = float(spot.iloc[entry_index]["open"])
                        trade_direction = -direction
                        extreme = float(pre["high"].max()) if direction > 0 else float(pre["low"].min())
                        structural = abs(entry - (extreme + direction * float(geometry["extreme_buffer_pips"]) * PIP)) / PIP
                        stop_pips = max(float(geometry["minimum_stop_pips"]), structural)
                        horizon = spot.iloc[entry_index:entry_index + int(geometry["maximum_horizon_m5_bars"])]
                        treatment = gross_outcome(horizon, entry=entry, direction=trade_direction, stop_pips=stop_pips, target_r=float(geometry["target_r"]), cost_pips=float(geometry["fixed_round_trip_cost_pips"]))
                        opposite = gross_outcome(horizon, entry=entry, direction=-trade_direction, stop_pips=stop_pips, target_r=float(geometry["target_r"]), cost_pips=float(geometry["fixed_round_trip_cost_pips"]))
                        delay_index = entry_index + 6
                        delayed = {"net_r": None, "exit": "NO_BARS"}
                        if delay_index < len(spot):
                            delayed_entry = float(spot.iloc[delay_index]["open"])
                            delayed_horizon = spot.iloc[delay_index:delay_index + int(geometry["maximum_horizon_m5_bars"])]
                            delayed = gross_outcome(delayed_horizon, entry=delayed_entry, direction=trade_direction, stop_pips=stop_pips, target_r=float(geometry["target_r"]), cost_pips=float(geometry["fixed_round_trip_cost_pips"]))
                        events.append({
                            "event_id": f"LONDON_FIX_{local_date.isoformat()}", "local_date": local_date.isoformat(),
                            "decision_time_utc": confirm_index.isoformat().replace("+00:00", "Z"),
                            "pre_fix_displacement_pips": round(displacement, 4), "cme_volume_ratio": round(cme_volume / volume_baseline, 6),
                            "direction": "SHORT" if trade_direction < 0 else "LONG", "stop_pips": round(stop_pips, 4),
                            "treatment": treatment, "opposite_control": opposite, "delay_control": delayed,
                        })
        displacement_history.append(abs(displacement)); cme_volume_history.append(cme_volume)
    return events


def summarize(events: list[dict[str, Any]], key: str) -> dict[str, Any]:
    values = [float(event[key]["net_r"]) for event in events if event[key].get("net_r") is not None]
    months: dict[str, list[float]] = defaultdict(list)
    for event in events:
        value = event[key].get("net_r")
        if value is not None:
            months[event["local_date"][:7]].append(float(value))
    month_means = [sum(items) / len(items) for items in months.values()]
    return {
        "count": len(values), "average_net_r": round(sum(values) / len(values), 6) if values else None,
        "median_net_r": round(median(values), 6) if values else None,
        "positive_net_r_rate": round(sum(value > 0 for value in values) / len(values), 6) if values else None,
        "positive_month_rate": round(sum(value > 0 for value in month_means) / len(month_means), 6) if month_means else None,
        "worst_month_average_net_r": round(min(month_means), 6) if month_means else None,
        "calendar_month_count": len(month_means),
    }


def gate(metrics: dict[str, Any], opposite: dict[str, Any], delay: dict[str, Any], gates: dict[str, Any], *, minimum_count_key: str) -> dict[str, bool]:
    return {
        "minimum_events": metrics["count"] >= int(gates[minimum_count_key]),
        "minimum_average_net_r": metrics["average_net_r"] is not None and metrics["average_net_r"] >= float(gates["minimum_average_net_r"]),
        "positive_median": metrics["median_net_r"] is not None and metrics["median_net_r"] > float(gates["minimum_median_net_r_exclusive"]),
        "minimum_positive_rate": metrics["positive_net_r_rate"] is not None and metrics["positive_net_r_rate"] >= float(gates["minimum_positive_net_r_rate"]),
        "minimum_positive_month_rate": metrics["positive_month_rate"] is not None and metrics["positive_month_rate"] >= float(gates["minimum_positive_month_rate"]),
        "minimum_worst_month": metrics["worst_month_average_net_r"] is not None and metrics["worst_month_average_net_r"] >= float(gates["minimum_worst_month_average_net_r"]),
        "edge_over_opposite": metrics["average_net_r"] is not None and opposite["average_net_r"] is not None and metrics["average_net_r"] - opposite["average_net_r"] >= float(gates["minimum_average_net_r_lift_over_each_control"]),
        "edge_over_delay": metrics["average_net_r"] is not None and delay["average_net_r"] is not None and metrics["average_net_r"] - delay["average_net_r"] >= float(gates["minimum_average_net_r_lift_over_each_control"]),
    }


def run_study(spot_manifest: Path, cme_manifest: Path, contract_path: Path) -> dict[str, Any]:
    contract = read_json(contract_path)
    if contract.get("schema") != "EUR_DAILY_LONDON_FIX_INVENTORY_REVERSAL_CONTRACT_V1":
        raise ValueError("unsupported London-fix contract")
    spot_evidence, spot = load_spot(spot_manifest)
    cme_evidence, cme = load_cme(cme_manifest, spot.index.min().to_pydatetime(), (spot.index.max() + timedelta(days=1)).to_pydatetime())
    events = build_events(spot, cme, contract)
    development_start, development_end = [parse_time(value) for value in contract["population"]["development"]]
    validation_start, validation_end = [parse_time(value) for value in contract["population"]["validation"]]
    confirmation_start = parse_time(contract["population"]["sealed_confirmation_start"])
    development = [event for event in events if development_start <= parse_time(event["decision_time_utc"]) < development_end]
    validation = [event for event in events if validation_start <= parse_time(event["decision_time_utc"]) < validation_end]
    confirmation_ids = sorted(event["event_id"] for event in events if parse_time(event["decision_time_utc"]) >= confirmation_start)
    dev = {key: summarize(development, key) for key in ("treatment", "opposite_control", "delay_control")}
    dev_checks = gate(dev["treatment"], dev["opposite_control"], dev["delay_control"], contract["review_gates"], minimum_count_key="minimum_development_events")
    development_passed = all(dev_checks.values())
    validation_result = None
    validation_checks = None
    if development_passed:
        validation_result = {key: summarize(validation, key) for key in ("treatment", "opposite_control", "delay_control")}
        validation_checks = gate(validation_result["treatment"], validation_result["opposite_control"], validation_result["delay_control"], contract["review_gates"], minimum_count_key="minimum_validation_events")
    return {
        "schema": SCHEMA, "study_id": contract["study_id"],
        "status": "VALIDATION_SURVIVOR_AWAITING_CONFIRMATION" if validation_checks and all(validation_checks.values()) else "DEVELOPMENT_REJECTED" if not development_passed else "VALIDATION_REJECTED",
        "sources": {"spot_manifest_id": spot_evidence["manifest_id"], "cme_manifest_id": cme_evidence["manifest_id"]},
        "population": {"all_triggered_events": len(events), "development_events": len(development), "validation_events_available": len(validation), "sealed_confirmation_event_count": len(confirmation_ids)},
        "development_metrics": dev, "development_gate_checks": dev_checks,
        "validation_metrics": validation_result, "validation_gate_checks": validation_checks,
        "confirmation": {"evaluated": False, "event_id_sha256": hashlib.sha256("\n".join(confirmation_ids).encode()).hexdigest()},
        "authority": {"research_only": True, "finding_activates_strategy": False, "lifecycle_or_execution_changed": False},
    }
