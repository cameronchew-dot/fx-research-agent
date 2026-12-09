from __future__ import annotations

import gzip
import hashlib
import json
import math
from collections import defaultdict
from datetime import timedelta
from pathlib import Path
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo

from fx_research_agent.london_fix_inventory_reversal import (
    gross_outcome,
    parse_time,
    read_json,
)
from fx_research_agent.tail_risk import tail_risk_gate, tail_risk_metrics


SCHEMA = "EUR_BOND_SPREAD_CATCHUP_REPORT_V1"
PIP = 0.0001


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_h1(manifest_path: Path, expected_instrument: str):
    import pandas as pd

    manifest = read_json(manifest_path)
    if (
        manifest.get("schema") != "FX_MARKET_DATA_EXPORT_V1"
        or manifest.get("instrument") != expected_instrument
        or manifest.get("source_system") != "EUR_BOT_SEALED_HISTORICAL_CANDLES"
    ):
        raise ValueError(f"unsupported historical evidence: {expected_instrument}")
    safety = manifest.get("safety") or {}
    if (
        safety.get("market_data_only") is not True
        or safety.get("research_outcomes_exported") is not False
        or safety.get("broker_account_data_exported") is not False
    ):
        raise ValueError(f"unsafe historical evidence: {expected_instrument}")
    payload_path = manifest_path.parent / str(manifest.get("payload_path") or "")
    if (
        not payload_path.is_file()
        or sha256_file(payload_path) != manifest.get("payload_sha256")
    ):
        raise ValueError(f"historical evidence hash mismatch: {expected_instrument}")
    with gzip.open(payload_path, "rt", encoding="utf-8") as handle:
        payload = json.load(handle)
    if (
        payload.get("schema") != "FX_HISTORICAL_MARKET_DATA_PAYLOAD_V1"
        or payload.get("manifest_id") != manifest.get("manifest_id")
        or payload.get("instrument") != expected_instrument
    ):
        raise ValueError(f"historical payload mismatch: {expected_instrument}")
    rows = [
        row
        for row in payload.get("completed_candles") or []
        if row.get("granularity") == "H1"
    ]
    if len(rows) != int((manifest.get("row_counts") or {}).get("H1") or -1):
        raise ValueError(f"historical row count mismatch: {expected_instrument}")
    frame = pd.DataFrame(rows)
    frame["start"] = pd.to_datetime(frame["candle_time_utc"], utc=True)
    frame["end"] = pd.to_datetime(frame["candle_end_time_utc"], utc=True)
    return manifest, frame.set_index("start").sort_index()


def true_range(frame: Any):
    previous_close = frame["close"].shift(1)
    return (
        (frame["high"] - frame["low"]).to_frame("intrabar")
        .join((frame["high"] - previous_close).abs().rename("up_gap"))
        .join((frame["low"] - previous_close).abs().rename("down_gap"))
        .max(axis=1)
    )


def robust_z(value: float, history: list[float]) -> float | None:
    if not history:
        return None
    center = median(history)
    mad = median(abs(item - center) for item in history)
    scale = 1.4826 * mad
    if scale <= 0:
        return None
    return (value - center) / scale


def synchronize(spot: Any, germany: Any, us: Any):
    common = spot.index.intersection(germany.index).intersection(us.index)
    joined = spot.loc[common, ["open", "high", "low", "close"]].copy()
    joined.columns = [f"spot_{column}" for column in joined.columns]
    joined["de_close"] = germany.loc[common, "close"].astype(float)
    joined["us_close"] = us.loc[common, "close"].astype(float)
    joined["spot_atr"] = true_range(spot).rolling(14, min_periods=14).mean().reindex(common)
    return joined.dropna()


def build_candidates(
    frame: Any,
    contract: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    zone = ZoneInfo("America/New_York")
    signal = contract["signal"]
    geometry = contract["execution_geometry"]
    lookback = int(signal["bond_return_lookback_hours"])
    baseline_count = int(signal["same_new_york_local_hour_baseline_observations"])
    histories: dict[int, list[float]] = defaultdict(list)
    feature_rows = []
    funnel = {
        "synchronized_complete_h1_bars": len(frame),
        "contiguous_three_hour_windows": 0,
        "baseline_ready_bars": 0,
        "differential_shock_bars": 0,
        "spot_lag_condition_bars": 0,
        "independent_candidates": 0,
    }
    for position, (timestamp, row) in enumerate(frame.iterrows()):
        feature = None
        prior_position = position - lookback
        if prior_position >= 0:
            prior_timestamp = frame.index[prior_position]
            if timestamp - prior_timestamp == timedelta(hours=lookback):
                funnel["contiguous_three_hour_windows"] += 1
                prior = frame.iloc[prior_position]
                de_return = 100.0 * math.log(float(row["de_close"]) / float(prior["de_close"]))
                us_return = 100.0 * math.log(float(row["us_close"]) / float(prior["us_close"]))
                spread = de_return - us_return
                local_hour = timestamp.tz_convert(zone).hour
                history = histories[local_hour]
                z_score = robust_z(spread, history[-baseline_count:]) if len(history) >= baseline_count else None
                if z_score is not None:
                    funnel["baseline_ready_bars"] += 1
                    spot_move_pips = (
                        float(row["spot_close"]) - float(prior["spot_close"])
                    ) / PIP
                    atr_pips = float(row["spot_atr"]) / PIP
                    feature = {
                        "spread_shock_pct": spread,
                        "spread_robust_z": z_score,
                        "spot_move_pips": spot_move_pips,
                        "spot_atr_pips": atr_pips,
                    }
                history.append(spread)
        feature_rows.append(feature)

    candidates = []
    blocked_until = None
    for position, feature in enumerate(feature_rows[:-1]):
        if feature is None:
            continue
        if (
            abs(float(feature["spread_shock_pct"]))
            < float(signal["absolute_spread_shock_pct_minimum"])
            or abs(float(feature["spread_robust_z"]))
            < float(signal["robust_z_minimum_absolute"])
        ):
            continue
        funnel["differential_shock_bars"] += 1
        if abs(float(feature["spot_move_pips"])) > (
            float(signal["maximum_absolute_same_window_spot_move_atr_fraction"])
            * float(feature["spot_atr_pips"])
        ):
            continue
        funnel["spot_lag_condition_bars"] += 1
        timestamp = frame.index[position]
        if blocked_until is not None and timestamp < blocked_until:
            continue
        direction = -1 if float(feature["spread_shock_pct"]) > 0 else 1
        stop_pips = max(
            float(geometry["minimum_stop_pips"]),
            float(geometry["atr_stop_multiple"]) * float(feature["spot_atr_pips"]),
        )
        candidates.append(
            {
                "event_id": f"BOND_SPREAD_CATCHUP_{timestamp.isoformat()}",
                "decision_time_utc": timestamp.isoformat().replace("+00:00", "Z"),
                "direction": "LONG" if direction > 0 else "SHORT",
                "spread_shock_pct": round(float(feature["spread_shock_pct"]), 6),
                "spread_robust_z": round(float(feature["spread_robust_z"]), 6),
                "spot_move_pips": round(float(feature["spot_move_pips"]), 4),
                "spot_atr_pips": round(float(feature["spot_atr_pips"]), 4),
                "stop_pips": round(stop_pips, 4),
                "_entry_position": position + 1,
                "_direction": direction,
            }
        )
        blocked_until = timestamp + timedelta(
            hours=int(geometry["maximum_horizon_h1_bars"])
        )
    funnel["independent_candidates"] = len(candidates)
    return candidates, funnel


def score_candidates(
    candidates: list[dict[str, Any]],
    frame: Any,
    geometry: dict[str, Any],
) -> list[dict[str, Any]]:
    import pandas as pd

    prefix = "spot_" if "spot_open" in frame.columns else ""
    spot = pd.DataFrame(
        {
            "open": frame[f"{prefix}open"],
            "high": frame[f"{prefix}high"],
            "low": frame[f"{prefix}low"],
            "close": frame[f"{prefix}close"],
        },
        index=frame.index,
    )
    horizon_count = int(
        geometry.get("maximum_horizon_h1_bars")
        or geometry.get("maximum_horizon_m15_bars")
        or geometry["maximum_horizon_m5_bars"]
    )
    delay_bars = int(geometry.get("delay_control_bars") or 1)
    target_r = float(geometry["target_r"])
    cost_pips = float(geometry["fixed_round_trip_cost_pips"])
    scored = []
    for candidate in candidates:
        entry_position = int(candidate["_entry_position"])
        direction = int(candidate["_direction"])
        entry = float(spot.iloc[entry_position]["open"])
        stop_pips = float(candidate["stop_pips"])
        horizon = spot.iloc[entry_position:entry_position + horizon_count]
        delay_position = entry_position + delay_bars
        delay_entry = (
            float(spot.iloc[delay_position]["open"])
            if delay_position < len(spot)
            else entry
        )
        event = {
            key: value
            for key, value in candidate.items()
            if not key.startswith("_")
        }
        event["treatment"] = gross_outcome(
            horizon, entry=entry, direction=direction, stop_pips=stop_pips,
            target_r=target_r, cost_pips=cost_pips,
        )
        event["opposite_control"] = gross_outcome(
            horizon, entry=entry, direction=-direction, stop_pips=stop_pips,
            target_r=target_r, cost_pips=cost_pips,
        )
        event["delay_control"] = gross_outcome(
            spot.iloc[delay_position:delay_position + horizon_count],
            entry=delay_entry, direction=direction, stop_pips=stop_pips,
            target_r=target_r, cost_pips=cost_pips,
        )
        scored.append(event)
    return scored


def summarize(events: list[dict[str, Any]], key: str) -> dict[str, Any]:
    values = [
        float(event[key]["net_r"])
        for event in events
        if event[key].get("net_r") is not None
    ]
    months: dict[str, list[float]] = defaultdict(list)
    for event in events:
        value = event[key].get("net_r")
        if value is not None:
            months[event["decision_time_utc"][:7]].append(float(value))
    month_summaries = {
        month: {
            "count": len(items),
            "average_net_r": sum(items) / len(items),
        }
        for month, items in months.items()
    }
    month_means = [
        item["average_net_r"] for item in month_summaries.values()
    ]
    worst_month = (
        min(
            month_summaries,
            key=lambda month: month_summaries[month]["average_net_r"],
        )
        if month_summaries else None
    )
    positive = sorted((value for value in values if value > 0), reverse=True)
    top_count = max(1, math.ceil(len(values) * 0.05)) if values else 0
    positive_total = sum(positive)
    return {
        "count": len(values),
        "average_net_r": round(sum(values) / len(values), 6) if values else None,
        "median_net_r": round(median(values), 6) if values else None,
        "positive_net_r_rate": round(
            sum(value > 0 for value in values) / len(values), 6
        ) if values else None,
        "positive_month_rate": round(
            sum(value > 0 for value in month_means) / len(month_means), 6
        ) if month_means else None,
        "worst_month_average_net_r": round(min(month_means), 6) if month_means else None,
        "worst_month": worst_month,
        "worst_month_event_count": (
            month_summaries[worst_month]["count"] if worst_month else None
        ),
        "top_five_percent_positive_r_contribution_fraction": round(
            sum(positive[:top_count]) / positive_total, 6
        ) if positive_total > 0 else None,
        "calendar_month_count": len(month_means),
    }


def gate(
    metrics: dict[str, Any],
    opposite: dict[str, Any],
    delay: dict[str, Any],
    gates: dict[str, Any],
    minimum_key: str,
) -> dict[str, bool]:
    return {
        "minimum_events": metrics["count"] >= int(gates[minimum_key]),
        "minimum_average_net_r": metrics["average_net_r"] is not None and metrics["average_net_r"] >= float(gates["minimum_average_net_r"]),
        "positive_median": metrics["median_net_r"] is not None and metrics["median_net_r"] > float(gates["minimum_median_net_r_exclusive"]),
        "minimum_positive_rate": metrics["positive_net_r_rate"] is not None and metrics["positive_net_r_rate"] >= float(gates["minimum_positive_net_r_rate"]),
        "minimum_positive_month_rate": metrics["positive_month_rate"] is not None and metrics["positive_month_rate"] >= float(gates["minimum_positive_month_rate"]),
        "minimum_worst_month": metrics["worst_month_average_net_r"] is not None and metrics["worst_month_average_net_r"] >= float(gates["minimum_worst_month_average_net_r"]),
        "tail_contribution": metrics["top_five_percent_positive_r_contribution_fraction"] is not None and metrics["top_five_percent_positive_r_contribution_fraction"] <= float(gates["maximum_top_five_percent_positive_r_contribution_fraction"]),
        "edge_over_opposite": metrics["average_net_r"] is not None and opposite["average_net_r"] is not None and metrics["average_net_r"] - opposite["average_net_r"] >= float(gates["minimum_average_net_r_lift_over_each_control"]),
        "edge_over_delay": metrics["average_net_r"] is not None and delay["average_net_r"] is not None and metrics["average_net_r"] - delay["average_net_r"] >= float(gates["minimum_average_net_r_lift_over_each_control"]),
    }


def run_study(
    spot_manifest: Path,
    germany_manifest: Path,
    us_manifest: Path,
    contract_path: Path,
) -> dict[str, Any]:
    contract = read_json(contract_path)
    if contract.get("schema") != "EUR_BOND_SPREAD_CATCHUP_CONTRACT_V1":
        raise ValueError("unsupported bond-spread catch-up contract")
    spot_evidence, spot = load_h1(spot_manifest, "EUR_USD")
    germany_evidence, germany = load_h1(germany_manifest, "DE10YB_EUR")
    us_evidence, us = load_h1(us_manifest, "USB10Y_USD")
    frame = synchronize(spot, germany, us)
    candidates, funnel = build_candidates(frame, contract)
    dev_start, dev_end = [parse_time(value) for value in contract["population"]["development"]]
    val_start, val_end = [parse_time(value) for value in contract["population"]["validation"]]
    confirmation_start = parse_time(contract["population"]["sealed_confirmation_start"])
    development_candidates = [
        event for event in candidates
        if dev_start <= parse_time(event["decision_time_utc"]) < dev_end
    ]
    validation_candidates = [
        event for event in candidates
        if val_start <= parse_time(event["decision_time_utc"]) < val_end
    ]
    confirmation_ids = sorted(
        event["event_id"] for event in candidates
        if parse_time(event["decision_time_utc"]) >= confirmation_start
    )
    development = score_candidates(
        development_candidates, frame, contract["execution_geometry"]
    )
    development_metrics = {
        key: summarize(development, key)
        for key in ("treatment", "opposite_control", "delay_control")
    }
    development_checks = gate(
        development_metrics["treatment"],
        development_metrics["opposite_control"],
        development_metrics["delay_control"],
        contract["review_gates"],
        "minimum_development_events",
    )
    validation_metrics = None
    validation_checks = None
    if all(development_checks.values()):
        validation = score_candidates(
            validation_candidates, frame, contract["execution_geometry"]
        )
        validation_metrics = {
            key: summarize(validation, key)
            for key in ("treatment", "opposite_control", "delay_control")
        }
        validation_checks = gate(
            validation_metrics["treatment"],
            validation_metrics["opposite_control"],
            validation_metrics["delay_control"],
            contract["review_gates"],
            "minimum_validation_events",
        )
    return {
        "schema": SCHEMA,
        "study_id": contract["study_id"],
        "status": (
            "VALIDATION_SURVIVOR_AWAITING_CONFIRMATION"
            if validation_checks and all(validation_checks.values())
            else "DEVELOPMENT_REJECTED"
            if not all(development_checks.values())
            else "VALIDATION_REJECTED"
        ),
        "sources": {
            "spot_manifest_id": spot_evidence["manifest_id"],
            "germany_manifest_id": germany_evidence["manifest_id"],
            "us_manifest_id": us_evidence["manifest_id"],
        },
        "trigger_funnel": funnel,
        "population": {
            "all_triggered_events": len(candidates),
            "development_events": len(development_candidates),
            "validation_events_available": len(validation_candidates),
            "sealed_confirmation_event_count": len(confirmation_ids),
        },
        "development_metrics": development_metrics,
        "development_gate_checks": development_checks,
        "validation_metrics": validation_metrics,
        "validation_gate_checks": validation_checks,
        "confirmation": {
            "evaluated": False,
            "event_id_sha256": hashlib.sha256(
                "\n".join(confirmation_ids).encode()
            ).hexdigest(),
        },
        "authority": {
            "research_only": True,
            "finding_activates_strategy": False,
            "lifecycle_or_execution_changed": False,
        },
    }


def validation_gate_v2(
    metrics: dict[str, Any],
    opposite: dict[str, Any],
    delay: dict[str, Any],
    gates: dict[str, Any],
    tail_metrics: dict[str, Any],
    tail_policy: dict[str, Any],
) -> dict[str, bool]:
    checks = {
        "minimum_events": metrics["count"] >= int(gates["minimum_events"]),
        "minimum_average_net_r": metrics["average_net_r"] is not None and metrics["average_net_r"] >= float(gates["minimum_average_net_r"]),
        "positive_median": metrics["median_net_r"] is not None and metrics["median_net_r"] > float(gates["minimum_median_net_r_exclusive"]),
        "minimum_positive_rate": metrics["positive_net_r_rate"] is not None and metrics["positive_net_r_rate"] >= float(gates["minimum_positive_net_r_rate"]),
        "minimum_positive_month_rate": metrics["positive_month_rate"] is not None and metrics["positive_month_rate"] >= float(gates["minimum_positive_month_rate"]),
        "minimum_calendar_months": metrics["calendar_month_count"] >= int(gates["minimum_calendar_months_with_events"]),
        "tail_contribution": metrics["top_five_percent_positive_r_contribution_fraction"] is not None and metrics["top_five_percent_positive_r_contribution_fraction"] <= float(gates["maximum_top_five_percent_positive_r_contribution_fraction"]),
        "edge_over_opposite": metrics["average_net_r"] is not None and opposite["average_net_r"] is not None and metrics["average_net_r"] - opposite["average_net_r"] >= float(gates["minimum_average_net_r_lift_over_each_control"]),
        "edge_over_delay": metrics["average_net_r"] is not None and delay["average_net_r"] is not None and metrics["average_net_r"] - delay["average_net_r"] >= float(gates["minimum_average_net_r_lift_over_each_control"]),
    }
    checks.update(tail_risk_gate(tail_metrics, tail_policy))
    return checks


def run_v2_validation(
    spot_manifest: Path,
    germany_manifest: Path,
    us_manifest: Path,
    contract_path: Path,
    tail_policy_path: Path,
) -> dict[str, Any]:
    contract = read_json(contract_path)
    if contract.get("schema") != "EUR_BOND_SPREAD_CATCHUP_CONTRACT_V2":
        raise ValueError("unsupported bond-spread catch-up V2 contract")
    tail_policy = read_json(tail_policy_path)
    if (
        tail_policy.get("schema") != "UNIVERSAL_TAIL_RISK_GATE_CONTRACT_V2"
        or tail_policy.get("policy_id") != contract.get("tail_policy_id")
    ):
        raise ValueError("unsupported universal tail-risk policy")
    spot_evidence, spot = load_h1(spot_manifest, "EUR_USD")
    germany_evidence, germany = load_h1(germany_manifest, "DE10YB_EUR")
    us_evidence, us = load_h1(us_manifest, "USB10Y_USD")
    frame = synchronize(spot, germany, us)
    candidates, funnel = build_candidates(frame, contract)
    design_start, design_end = [
        parse_time(value) for value in contract["population"]["design_training"]
    ]
    validation_start, validation_end = [
        parse_time(value) for value in contract["population"]["validation"]
    ]
    confirmation_start = parse_time(
        contract["population"]["sealed_confirmation_start"]
    )
    design_candidates = [
        event for event in candidates
        if design_start <= parse_time(event["decision_time_utc"]) < design_end
    ]
    validation_candidates = [
        event for event in candidates
        if validation_start <= parse_time(event["decision_time_utc"]) < validation_end
    ]
    confirmation_ids = sorted(
        event["event_id"] for event in candidates
        if parse_time(event["decision_time_utc"]) >= confirmation_start
    )
    validation = score_candidates(
        validation_candidates, frame, contract["execution_geometry"]
    )
    metrics = {
        key: summarize(validation, key)
        for key in ("treatment", "opposite_control", "delay_control")
    }
    month_policy = tail_policy["eligible_month_tail"]
    sequence_policy = tail_policy["event_sequence_tail"]
    tail_metrics = {
        key: tail_risk_metrics(
            validation,
            key,
            minimum_events_per_month=int(
                month_policy["minimum_events_per_month"]
            ),
            rolling_event_window=int(
                sequence_policy["rolling_event_window"]
            ),
        )
        for key in ("treatment", "opposite_control", "delay_control")
    }
    checks = validation_gate_v2(
        metrics["treatment"],
        metrics["opposite_control"],
        metrics["delay_control"],
        contract["validation_gates"],
        tail_metrics["treatment"],
        tail_policy,
    )
    return {
        "schema": "EUR_BOND_SPREAD_CATCHUP_VALIDATION_REPORT_V2",
        "study_id": contract["study_id"],
        "tail_policy_id": tail_policy["policy_id"],
        "status": (
            "VALIDATION_SURVIVOR_AWAITING_CONFIRMATION_REVIEW"
            if all(checks.values())
            else "VALIDATION_REJECTED"
        ),
        "sources": {
            "spot_manifest_id": spot_evidence["manifest_id"],
            "germany_manifest_id": germany_evidence["manifest_id"],
            "us_manifest_id": us_evidence["manifest_id"],
        },
        "trigger_funnel": funnel,
        "population": {
            "design_training_candidates_not_scored": len(design_candidates),
            "validation_events_scored": len(validation_candidates),
            "sealed_confirmation_event_count": len(confirmation_ids),
        },
        "validation_metrics": metrics,
        "validation_tail_metrics": tail_metrics,
        "validation_gate_checks": checks,
        "confirmation": {
            "evaluated": False,
            "event_id_sha256": hashlib.sha256(
                "\n".join(confirmation_ids).encode()
            ).hexdigest(),
        },
        "authority": {
            "research_only": True,
            "finding_activates_strategy": False,
            "confirmation_requires_separate_human_review": True,
            "lifecycle_or_execution_changed": False,
        },
    }
