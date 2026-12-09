from __future__ import annotations

import hashlib
import math
from collections import defaultdict
from datetime import timedelta
from pathlib import Path
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo

import pyarrow.parquet as pq

from fx_research_agent.london_fix_inventory_reversal import (
    gross_outcome,
    load_spot,
    parse_time,
    read_json,
)


SCHEMA = "EUR_6E_ABSORPTION_PRIOR_DAY_REVERSAL_REPORT_V1"
PIP = 0.0001


def aggregate_spot_m15(frame: Any):
    bars = frame.resample("15min", label="left", closed="left").agg({
        "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum", "end": "max",
    })
    counts = frame["close"].resample("15min", label="left", closed="left").count()
    return bars[counts >= 3].dropna(subset=["open", "high", "low", "close"])


def load_cme_m15(cme_manifest_path: Path, first: Any, last: Any):
    manifest = read_json(cme_manifest_path)
    if manifest.get("schema") != "FX_MARKET_DATA_EXPORT_V1" or manifest.get("instrument") != "6E" or manifest.get("provider_provenance", {}).get("derivation_algorithm") != "CME_FX_CAUSAL_CONTINUOUS_V1":
        raise ValueError("unsupported causal CME evidence")
    path = cme_manifest_path.parent / "continuous_bars_1m.parquet"
    table = pq.read_table(
        path,
        columns=["event_time_utc", "adjusted_open", "adjusted_high", "adjusted_low", "adjusted_close", "volume"],
        filters=[("event_time_utc", ">=", first), ("event_time_utc", "<", last)],
    )
    frame = table.to_pandas().set_index("event_time_utc").sort_index()
    bars = frame.resample("15min", label="left", closed="left").agg({
        "adjusted_open": "first", "adjusted_high": "max", "adjusted_low": "min",
        "adjusted_close": "last", "volume": "sum",
    })
    counts = frame["adjusted_close"].resample("15min", label="left", closed="left").count()
    return manifest, bars[counts >= 10].dropna(subset=["adjusted_open", "adjusted_high", "adjusted_low", "adjusted_close"])


def trading_date(timestamp: Any, zone: ZoneInfo):
    return (timestamp.tz_convert(zone) - timedelta(hours=17)).date()


def add_prior_day_levels(spot: Any, zone: ZoneInfo, minimum_bars: int):
    result = spot.copy()
    result["trading_date"] = [trading_date(timestamp, zone) for timestamp in result.index]
    summaries = result.groupby("trading_date").agg(
        day_high=("high", "max"),
        day_low=("low", "min"),
        complete_bar_count=("close", "count"),
    )
    summaries = summaries[summaries["complete_bar_count"] >= minimum_bars]
    dates = list(summaries.index)
    prior = {dates[index]: summaries.iloc[index - 1] for index in range(1, len(dates))}
    result["prior_high"] = [float(prior[value]["day_high"]) if value in prior else float("nan") for value in result["trading_date"]]
    result["prior_low"] = [float(prior[value]["day_low"]) if value in prior else float("nan") for value in result["trading_date"]]
    return result


def build_cme_features(cme: Any, zone: ZoneInfo, minimum_history: int):
    rows = cme.copy()
    previous_close = rows["adjusted_close"].shift(1)
    rows["true_range"] = (
        (rows["adjusted_high"] - rows["adjusted_low"]).to_frame("a")
        .join((rows["adjusted_high"] - previous_close).abs().rename("b"))
        .join((rows["adjusted_low"] - previous_close).abs().rename("c"))
        .max(axis=1)
    )
    histories: dict[tuple[int, int], dict[str, list[float]]] = defaultdict(lambda: {"volume": [], "range": []})
    features = []
    for timestamp, row in rows.iterrows():
        local = timestamp.tz_convert(zone)
        key = (local.hour, local.minute)
        history = histories[key]
        volume = float(row["volume"]); true_range = float(row["true_range"])
        volume_baseline = median(history["volume"][-20:]) if len(history["volume"]) >= minimum_history else None
        range_baseline = median(history["range"][-20:]) if len(history["range"]) >= minimum_history else None
        prior_close = float(previous_close.loc[timestamp]) if math.isfinite(float(previous_close.loc[timestamp])) else None
        upward = float(row["adjusted_high"]) - prior_close if prior_close is not None else 0.0
        downward = prior_close - float(row["adjusted_low"]) if prior_close is not None else 0.0
        attempted = "UP" if upward >= downward else "DOWN"
        span = float(row["adjusted_high"]) - float(row["adjusted_low"])
        features.append({
            "volume_ratio": volume / volume_baseline if volume_baseline else None,
            "range_ratio": true_range / range_baseline if range_baseline else None,
            "attempted_direction": attempted,
            "close_location": (float(row["adjusted_close"]) - float(row["adjusted_low"])) / span if span > 0 else 0.5,
        })
        if volume > 0 and true_range > 0:
            history["volume"].append(volume); history["range"].append(true_range)
    rows["absorption"] = features
    return rows


def build_candidates(
    spot: Any,
    cme: Any,
    contract: dict[str, Any],
) -> tuple[list[dict[str, Any]], Any]:
    zone = ZoneInfo("America/New_York")
    signal = contract["signal"]
    geometry = contract["execution_geometry"]
    spot = add_prior_day_levels(
        aggregate_spot_m15(spot),
        zone,
        int(contract["population"]["minimum_complete_prior_day_m15_bars"]),
    )
    cme = build_cme_features(cme, zone, int(signal["minimum_prior_slot_observations"]))
    common = spot.index.intersection(cme.index)
    spot = spot.loc[common]; cme = cme.loc[common]
    events = []
    used: set[tuple[Any, str]] = set()
    blocked_until = None
    for index, timestamp in enumerate(common[:-1]):
        if blocked_until is not None and timestamp < blocked_until:
            continue
        bar = spot.loc[timestamp]; context = cme.loc[timestamp, "absorption"]
        if not isinstance(context, dict) or context["volume_ratio"] is None or context["range_ratio"] is None:
            continue
        if context["volume_ratio"] < float(signal["cme_volume_ratio_minimum"]) or context["range_ratio"] > float(signal["cme_true_range_ratio_maximum"]):
            continue
        date = bar["trading_date"]
        setup = None
        if math.isfinite(float(bar["prior_high"])) and float(bar["high"]) >= float(bar["prior_high"]) and float(bar["close"]) < float(bar["prior_high"]) and context["attempted_direction"] == "UP" and context["close_location"] <= float(signal["high_test_requires_attempted_up_and_close_location_maximum"]):
            setup = ("PRIOR_HIGH", -1)
        elif math.isfinite(float(bar["prior_low"])) and float(bar["low"]) <= float(bar["prior_low"]) and float(bar["close"]) > float(bar["prior_low"]) and context["attempted_direction"] == "DOWN" and context["close_location"] >= float(signal["low_test_requires_attempted_down_and_close_location_minimum"]):
            setup = ("PRIOR_LOW", 1)
        if setup is None or (date, setup[0]) in used:
            continue
        entry_position = spot.index.get_loc(timestamp) + 1
        if entry_position >= len(spot):
            continue
        entry = float(spot.iloc[entry_position]["open"]); direction = setup[1]
        extreme = float(bar["high"]) if direction < 0 else float(bar["low"])
        structural = abs(entry - (extreme - direction * float(geometry["extreme_buffer_pips"]) * PIP)) / PIP
        stop_pips = max(float(geometry["minimum_stop_pips"]), structural)
        events.append({
            "event_id": f"6E_ABSORPTION_{timestamp.isoformat()}_{setup[0]}",
            "decision_time_utc": timestamp.isoformat().replace("+00:00", "Z"),
            "trading_date": str(date), "level": setup[0], "direction": "LONG" if direction > 0 else "SHORT",
            "volume_ratio": round(float(context["volume_ratio"]), 6), "range_ratio": round(float(context["range_ratio"]), 6),
            "stop_pips": round(stop_pips, 4),
            "_entry_position": entry_position,
            "_direction": direction,
        })
        used.add((date, setup[0]))
        blocked_until = timestamp + timedelta(
            minutes=15 * int(geometry["maximum_horizon_m15_bars"])
        )
    return events, spot


def score_candidates(
    candidates: list[dict[str, Any]],
    spot: Any,
    geometry: dict[str, Any],
) -> list[dict[str, Any]]:
    scored = []
    horizon_count = int(geometry["maximum_horizon_m15_bars"])
    target_r = float(geometry["target_r"])
    cost_pips = float(geometry["fixed_round_trip_cost_pips"])
    for candidate in candidates:
        entry_position = int(candidate["_entry_position"])
        direction = int(candidate["_direction"])
        entry = float(spot.iloc[entry_position]["open"])
        stop_pips = float(candidate["stop_pips"])
        horizon = spot.iloc[entry_position:entry_position + horizon_count]
        delay_position = entry_position + 1
        delay_entry = (
            float(spot.iloc[delay_position]["open"])
            if delay_position < len(spot)
            else entry
        )
        delay_horizon = spot.iloc[
            delay_position:delay_position + horizon_count
        ]
        event = {
            key: value
            for key, value in candidate.items()
            if not key.startswith("_")
        }
        event["treatment"] = gross_outcome(
            horizon, entry=entry, direction=direction,
            stop_pips=stop_pips, target_r=target_r, cost_pips=cost_pips,
        )
        event["opposite_control"] = gross_outcome(
            horizon, entry=entry, direction=-direction,
            stop_pips=stop_pips, target_r=target_r, cost_pips=cost_pips,
        )
        event["delay_control"] = gross_outcome(
            delay_horizon, entry=delay_entry, direction=direction,
            stop_pips=stop_pips, target_r=target_r, cost_pips=cost_pips,
        )
        scored.append(event)
    return scored


def summarize(events: list[dict[str, Any]], key: str) -> dict[str, Any]:
    values = [float(event[key]["net_r"]) for event in events if event[key].get("net_r") is not None]
    months: dict[str, list[float]] = defaultdict(list)
    for event in events:
        value = event[key].get("net_r")
        if value is not None:
            months[event["decision_time_utc"][:7]].append(float(value))
    month_means = [sum(items) / len(items) for items in months.values()]
    positive = sorted((value for value in values if value > 0), reverse=True)
    top_count = max(1, math.ceil(len(values) * 0.05)) if values else 0
    positive_total = sum(positive)
    return {
        "count": len(values), "average_net_r": round(sum(values) / len(values), 6) if values else None,
        "median_net_r": round(median(values), 6) if values else None,
        "positive_net_r_rate": round(sum(value > 0 for value in values) / len(values), 6) if values else None,
        "positive_month_rate": round(sum(value > 0 for value in month_means) / len(month_means), 6) if month_means else None,
        "worst_month_average_net_r": round(min(month_means), 6) if month_means else None,
        "top_five_percent_positive_r_contribution_fraction": round(sum(positive[:top_count]) / positive_total, 6) if positive_total > 0 else None,
        "calendar_month_count": len(month_means),
    }


def gate(metrics: dict[str, Any], opposite: dict[str, Any], delay: dict[str, Any], gates: dict[str, Any], minimum_key: str) -> dict[str, bool]:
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


def run_study(spot_manifest: Path, cme_manifest: Path, contract_path: Path) -> dict[str, Any]:
    contract = read_json(contract_path)
    if contract.get("schema") != "EUR_6E_ABSORPTION_PRIOR_DAY_REVERSAL_CONTRACT_V1":
        raise ValueError("unsupported absorption contract")
    spot_evidence, spot_m5 = load_spot(spot_manifest)
    cme_evidence, cme_m15 = load_cme_m15(cme_manifest, spot_m5.index.min().to_pydatetime(), (spot_m5.index.max() + timedelta(days=1)).to_pydatetime())
    candidates, aligned_spot = build_candidates(spot_m5, cme_m15, contract)
    dev_start, dev_end = [parse_time(value) for value in contract["population"]["development"]]
    val_start, val_end = [parse_time(value) for value in contract["population"]["validation"]]
    confirmation_start = parse_time(contract["population"]["sealed_confirmation_start"])
    development_candidates = [event for event in candidates if dev_start <= parse_time(event["decision_time_utc"]) < dev_end]
    validation_candidates = [event for event in candidates if val_start <= parse_time(event["decision_time_utc"]) < val_end]
    confirmation_ids = sorted(event["event_id"] for event in candidates if parse_time(event["decision_time_utc"]) >= confirmation_start)
    development = score_candidates(
        development_candidates,
        aligned_spot,
        contract["execution_geometry"],
    )
    dev = {key: summarize(development, key) for key in ("treatment", "opposite_control", "delay_control")}
    checks = gate(dev["treatment"], dev["opposite_control"], dev["delay_control"], contract["review_gates"], "minimum_development_events")
    dev_passed = all(checks.values())
    validation_metrics = None; validation_checks = None
    if dev_passed:
        validation = score_candidates(
            validation_candidates,
            aligned_spot,
            contract["execution_geometry"],
        )
        validation_metrics = {key: summarize(validation, key) for key in ("treatment", "opposite_control", "delay_control")}
        validation_checks = gate(validation_metrics["treatment"], validation_metrics["opposite_control"], validation_metrics["delay_control"], contract["review_gates"], "minimum_validation_events")
    return {
        "schema": SCHEMA, "study_id": contract["study_id"],
        "status": "VALIDATION_SURVIVOR_AWAITING_CONFIRMATION" if validation_checks and all(validation_checks.values()) else "DEVELOPMENT_REJECTED" if not dev_passed else "VALIDATION_REJECTED",
        "sources": {"spot_manifest_id": spot_evidence["manifest_id"], "cme_manifest_id": cme_evidence["manifest_id"]},
        "population": {"all_triggered_events": len(candidates), "development_events": len(development_candidates), "validation_events_available": len(validation_candidates), "sealed_confirmation_event_count": len(confirmation_ids)},
        "development_metrics": dev, "development_gate_checks": checks,
        "validation_metrics": validation_metrics, "validation_gate_checks": validation_checks,
        "confirmation": {"evaluated": False, "event_id_sha256": hashlib.sha256("\n".join(confirmation_ids).encode()).hexdigest()},
        "authority": {"research_only": True, "finding_activates_strategy": False, "lifecycle_or_execution_changed": False},
    }
