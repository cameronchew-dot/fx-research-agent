from __future__ import annotations

import gzip
import hashlib
import json
import math
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
import pyarrow.parquet as pq

from fx_research_agent.bond_spread_catchup import summarize, validation_gate_v2
from fx_research_agent.japan_holiday_calendar import is_bank_business_day, load_calendar
from fx_research_agent.london_fix_inventory_reversal import frame_slice, parse_time, read_json
from fx_research_agent.tail_risk import tail_risk_metrics


SCHEMA = "USDJPY_TOKYO_FIX_REVERSAL_REPORT_V1"
PIP = 0.01


def local_boundary(local_date: Any, value: str, zone: ZoneInfo) -> datetime:
    hour, minute = [int(part) for part in value.split(":")]
    return datetime.combine(local_date, time(hour, minute), zone).astimezone(
        timezone.utc
    )


def load_spot(manifest_path: Path):
    manifest = read_json(manifest_path)
    if (
        manifest.get("schema") != "FX_MARKET_DATA_EXPORT_V1"
        or manifest.get("instrument") != "USD_JPY"
        or manifest.get("source_system") != "EUR_BOT_SEALED_HISTORICAL_CANDLES"
    ):
        raise ValueError("unsupported USD/JPY evidence")
    safety = manifest.get("safety") or {}
    if (
        safety.get("market_data_only") is not True
        or safety.get("research_outcomes_exported") is not False
        or safety.get("broker_account_data_exported") is not False
    ):
        raise ValueError("unsafe USD/JPY evidence")
    path = manifest_path.parent / str(manifest.get("payload_path") or "")
    if (
        not path.is_file()
        or hashlib.sha256(path.read_bytes()).hexdigest() != manifest.get("payload_sha256")
    ):
        raise ValueError("USD/JPY evidence hash mismatch")
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        payload = json.load(handle)
    rows = [
        row for row in payload.get("completed_candles") or []
        if row.get("instrument") == "USD_JPY" and row.get("granularity") == "M15"
    ]
    frame = pd.DataFrame(rows)
    frame["start"] = pd.to_datetime(frame["candle_time_utc"], utc=True)
    frame["end"] = pd.to_datetime(frame["candle_end_time_utc"], utc=True)
    for column in ("open", "high", "low", "close"):
        frame[column] = frame[column].astype(float)
    return manifest, frame.set_index("start").sort_index()


def load_cme(manifest_path: Path, first: datetime, last: datetime):
    manifest = read_json(manifest_path)
    if (
        manifest.get("schema") != "FX_MARKET_DATA_EXPORT_V1"
        or manifest.get("instrument") != "6J"
        or (manifest.get("provider_provenance") or {}).get("derivation_algorithm")
        != "CME_FX_CAUSAL_CONTINUOUS_V1"
    ):
        raise ValueError("unsupported causal 6J evidence")
    path = manifest_path.parent / "continuous_bars_1m.parquet"
    table = pq.read_table(
        path,
        columns=[
            "event_time_utc",
            "adjusted_open",
            "adjusted_close",
            "volume",
            "roll_session",
        ],
        filters=[("event_time_utc", ">=", first), ("event_time_utc", "<", last)],
    )
    return manifest, table.to_pandas().set_index("event_time_utc").sort_index()


def _outcome(
    bars: Any,
    *,
    entry: float,
    direction: int,
    stop_pips: float,
    target_r: float,
    cost_pips: float,
) -> dict[str, Any]:
    stop = entry - direction * stop_pips * PIP
    target = entry + direction * stop_pips * target_r * PIP
    mfe, mae = 0.0, 0.0
    for _, bar in bars.iterrows():
        favorable = (
            (float(bar["high"]) - entry) / PIP
            if direction > 0 else (entry - float(bar["low"])) / PIP
        ) / stop_pips
        adverse = (
            (entry - float(bar["low"])) / PIP
            if direction > 0 else (float(bar["high"]) - entry) / PIP
        ) / stop_pips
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


def build_candidates(
    spot: Any,
    cme: Any,
    holidays: set[str],
    contract: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    zone = ZoneInfo(contract["population"]["timezone"])
    signal = contract["signal"]
    geometry = contract["execution_geometry"]
    local_dates = sorted(set(spot.index.tz_convert(zone).date))
    displacement_history: list[float] = []
    volume_history: list[float] = []
    candidates = []
    funnel = {
        "bank_business_days": 0,
        "complete_inventory_windows": 0,
        "baseline_ready_days": 0,
        "large_displacement_days": 0,
        "cme_participation_agreement_days": 0,
        "confirmed_reversal_days": 0,
        "independent_candidates": 0,
    }
    for local_date in local_dates:
        if not is_bank_business_day(local_date, holidays):
            continue
        funnel["bank_business_days"] += 1
        start = local_boundary(local_date, signal["inventory_measurement_window_local"][0], zone)
        boundary = local_boundary(local_date, signal["first_post_fix_boundary_local"], zone)
        confirm_end = local_boundary(local_date, signal["confirmation_window_local"][1], zone)
        inventory = frame_slice(spot, start, boundary)
        cme_inventory = frame_slice(cme, start, boundary)
        if (
            len(inventory) < int(signal["minimum_complete_inventory_m15_bars"])
            or cme_inventory.empty
            or bool(cme_inventory["roll_session"].fillna(False).any())
        ):
            continue
        funnel["complete_inventory_windows"] += 1
        open_price = float(inventory.iloc[0]["open"])
        boundary_close = float(inventory.iloc[-1]["close"])
        displacement = (boundary_close - open_price) / PIP
        cme_open = float(cme_inventory["adjusted_open"].dropna().iloc[0])
        cme_close = float(cme_inventory["adjusted_close"].dropna().iloc[-1])
        cme_direction = 1 if cme_close > cme_open else -1 if cme_close < cme_open else 0
        cme_volume = float(cme_inventory["volume"].fillna(0).sum())
        lookback = int(signal["minimum_prior_bank_days"])
        if len(displacement_history) >= lookback and len(volume_history) >= lookback:
            funnel["baseline_ready_days"] += 1
            threshold = max(
                float(signal["spot_displacement_minimum_pips"]),
                float(signal["spot_displacement_minimum_prior_20_median_multiple"])
                * median(displacement_history[-lookback:]),
            )
            direction = 1 if displacement > 0 else -1
            if abs(displacement) >= threshold:
                funnel["large_displacement_days"] += 1
                volume_baseline = median(volume_history[-lookback:])
                volume_ratio = cme_volume / volume_baseline if volume_baseline > 0 else 0.0
                if (
                    volume_ratio >= float(signal["cme_6j_volume_ratio_minimum"])
                    and (
                        not signal["cme_spot_direction_agreement_required"]
                        or cme_direction == direction
                    )
                ):
                    funnel["cme_participation_agreement_days"] += 1
                    confirmation = frame_slice(spot, boundary, confirm_end)
                    confirmation_time = None
                    for timestamp, bar in confirmation.iterrows():
                        body_pips = (float(bar["close"]) - float(bar["open"])) / PIP
                        retracement = direction * (
                            boundary_close - float(bar["close"])
                        ) / max(abs(displacement) * PIP, 1e-12)
                        if (
                            direction * body_pips <= -float(signal["confirmation_opposing_body_minimum_pips"])
                            and retracement >= float(signal["confirmation_minimum_retracement_fraction"])
                        ):
                            confirmation_time = timestamp
                            break
                    if confirmation_time is not None:
                        position = spot.index.get_indexer([confirmation_time])[0]
                        if position >= 0 and position + 1 < len(spot):
                            entry_position = position + 1
                            entry = float(spot.iloc[entry_position]["open"])
                            trade_direction = -direction
                            extreme = float(inventory["high"].max()) if direction > 0 else float(inventory["low"].min())
                            stop_price = extreme + direction * float(geometry["extreme_buffer_pips"]) * PIP
                            stop_pips = max(
                                float(geometry["minimum_stop_pips"]),
                                abs(entry - stop_price) / PIP,
                            )
                            candidates.append(
                                {
                                    "event_id": f"TOKYO_FIX_{local_date.isoformat()}",
                                    "decision_time_utc": confirmation_time.isoformat().replace("+00:00", "Z"),
                                    "local_date": local_date.isoformat(),
                                    "direction": "LONG" if trade_direction > 0 else "SHORT",
                                    "inventory_displacement_pips": round(displacement, 4),
                                    "cme_volume_ratio": round(volume_ratio, 6),
                                    "stop_pips": round(stop_pips, 4),
                                    "_entry_position": entry_position,
                                    "_direction": trade_direction,
                                }
                            )
                            funnel["confirmed_reversal_days"] += 1
        displacement_history.append(abs(displacement))
        if cme_volume > 0:
            volume_history.append(cme_volume)
    funnel["independent_candidates"] = len(candidates)
    return candidates, funnel


def score_candidates(candidates: list[dict[str, Any]], spot: Any, geometry: dict[str, Any]):
    horizon = int(geometry["maximum_horizon_m15_bars"])
    delay = int(geometry["delay_control_bars"])
    target_r = float(geometry["target_r"])
    cost = float(geometry["fixed_round_trip_cost_pips"])
    scored = []
    for candidate in candidates:
        entry_position = int(candidate["_entry_position"])
        direction = int(candidate["_direction"])
        entry = float(spot.iloc[entry_position]["open"])
        stop_pips = float(candidate["stop_pips"])
        delay_position = entry_position + delay
        event = {key: value for key, value in candidate.items() if not key.startswith("_")}
        event["treatment"] = _outcome(
            spot.iloc[entry_position:entry_position + horizon], entry=entry,
            direction=direction, stop_pips=stop_pips, target_r=target_r, cost_pips=cost,
        )
        event["opposite_control"] = _outcome(
            spot.iloc[entry_position:entry_position + horizon], entry=entry,
            direction=-direction, stop_pips=stop_pips, target_r=target_r, cost_pips=cost,
        )
        delay_entry = float(spot.iloc[delay_position]["open"]) if delay_position < len(spot) else entry
        event["delay_control"] = _outcome(
            spot.iloc[delay_position:delay_position + horizon], entry=delay_entry,
            direction=direction, stop_pips=stop_pips, target_r=target_r, cost_pips=cost,
        )
        scored.append(event)
    return scored


def run_study(
    spot_manifest: Path,
    cme_manifest: Path,
    holiday_manifest: Path,
    contract_path: Path,
    tail_policy_path: Path,
) -> dict[str, Any]:
    contract = read_json(contract_path)
    if contract.get("schema") != "USDJPY_TOKYO_FIX_REVERSAL_CONTRACT_V1":
        raise ValueError("unsupported Tokyo-fix contract")
    tail_policy = read_json(tail_policy_path)
    if (
        tail_policy.get("schema") != "UNIVERSAL_TAIL_RISK_GATE_CONTRACT_V2"
        or tail_policy.get("policy_id") != contract.get("tail_policy_id")
    ):
        raise ValueError("unsupported universal tail-risk policy")
    holiday_evidence, holidays = load_calendar(holiday_manifest)
    spot_evidence, spot = load_spot(spot_manifest)
    cme_evidence, cme = load_cme(
        cme_manifest,
        spot.index.min().to_pydatetime(),
        (spot.index.max() + timedelta(days=1)).to_pydatetime(),
    )
    candidates, funnel = build_candidates(spot, cme, holidays, contract)
    dev_start, dev_end = [parse_time(value) for value in contract["population"]["development"]]
    val_start, val_end = [parse_time(value) for value in contract["population"]["validation"]]
    confirmation_start = parse_time(contract["population"]["sealed_confirmation_start"])
    development_candidates = [event for event in candidates if dev_start <= parse_time(event["decision_time_utc"]) < dev_end]
    validation_candidates = [event for event in candidates if val_start <= parse_time(event["decision_time_utc"]) < val_end]
    confirmation_ids = sorted(event["event_id"] for event in candidates if parse_time(event["decision_time_utc"]) >= confirmation_start)
    development = score_candidates(development_candidates, spot, contract["execution_geometry"])
    metrics = {key: summarize(development, key) for key in ("treatment", "opposite_control", "delay_control")}
    month_policy = tail_policy["eligible_month_tail"]
    sequence_policy = tail_policy["event_sequence_tail"]
    tails = {
        key: tail_risk_metrics(
            development, key,
            minimum_events_per_month=int(month_policy["minimum_events_per_month"]),
            rolling_event_window=int(sequence_policy["rolling_event_window"]),
        )
        for key in ("treatment", "opposite_control", "delay_control")
    }
    dev_gates = dict(contract["review_gates"])
    dev_gates["minimum_events"] = dev_gates["minimum_development_events"]
    checks = validation_gate_v2(
        metrics["treatment"], metrics["opposite_control"], metrics["delay_control"],
        dev_gates, tails["treatment"], tail_policy,
    )
    validation_metrics = None
    validation_checks = None
    if all(checks.values()):
        validation = score_candidates(validation_candidates, spot, contract["execution_geometry"])
        validation_metrics = {key: summarize(validation, key) for key in ("treatment", "opposite_control", "delay_control")}
        validation_tails = {
            key: tail_risk_metrics(
                validation, key,
                minimum_events_per_month=int(month_policy["minimum_events_per_month"]),
                rolling_event_window=int(sequence_policy["rolling_event_window"]),
            )
            for key in ("treatment", "opposite_control", "delay_control")
        }
        val_gates = dict(contract["review_gates"])
        val_gates["minimum_events"] = val_gates["minimum_validation_events"]
        validation_checks = validation_gate_v2(
            validation_metrics["treatment"], validation_metrics["opposite_control"], validation_metrics["delay_control"],
            val_gates, validation_tails["treatment"], tail_policy,
        )
    return {
        "schema": SCHEMA,
        "study_id": contract["study_id"],
        "status": (
            "VALIDATION_SURVIVOR_AWAITING_CONFIRMATION_REVIEW"
            if validation_checks and all(validation_checks.values())
            else "DEVELOPMENT_REJECTED" if not all(checks.values()) else "VALIDATION_REJECTED"
        ),
        "sources": {
            "spot_manifest_id": spot_evidence["manifest_id"],
            "cme_manifest_id": cme_evidence["manifest_id"],
            "holiday_calendar_sha256": holiday_evidence["data_sha256"],
        },
        "trigger_funnel": funnel,
        "population": {
            "all_triggered_events": len(candidates),
            "development_events": len(development_candidates),
            "validation_events_available": len(validation_candidates),
            "sealed_confirmation_event_count": len(confirmation_ids),
        },
        "development_metrics": metrics,
        "development_tail_metrics": tails,
        "development_gate_checks": checks,
        "validation_metrics": validation_metrics,
        "validation_gate_checks": validation_checks,
        "confirmation": {
            "evaluated": False,
            "event_id_sha256": hashlib.sha256("\n".join(confirmation_ids).encode()).hexdigest(),
        },
        "authority": {
            "research_only": True,
            "finding_activates_strategy": False,
            "lifecycle_or_execution_changed": False,
        },
    }
