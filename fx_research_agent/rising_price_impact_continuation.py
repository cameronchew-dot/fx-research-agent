from __future__ import annotations

import hashlib
import math
from datetime import timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from fx_research_agent.bond_spread_catchup import summarize, validation_gate_v2
from fx_research_agent.futures_context_research import (
    _outcome,
    load_futures_m15,
    load_spot_m15,
)
from fx_research_agent.london_fix_inventory_reversal import parse_time, read_json
from fx_research_agent.tail_risk import tail_risk_metrics


SCHEMA = "EUR_6E_RISING_PRICE_IMPACT_CONTINUATION_REPORT_V1"
PIP = 0.0001


def classify_sequence(rows: list[dict[str, Any]], signal: dict[str, Any]) -> int | None:
    if len(rows) != int(signal["sequence_bars"]):
        return None
    directions = []
    impacts = []
    volume_ratios = []
    cumulative_move = 0.0
    for row in rows:
        required = ("open", "close", "volume_ratio", "source_minutes", "roll_session")
        if any(pd.isna(row.get(key)) for key in required):
            return None
        if bool(row["roll_session"]) or int(row["source_minutes"]) < int(signal["minimum_source_minutes_per_bar"]):
            return None
        body_pips = (float(row["close"]) - float(row["open"])) / PIP
        direction = 1 if body_pips > 0 else -1 if body_pips < 0 else 0
        ratio = float(row["volume_ratio"])
        if (
            direction == 0
            or ratio < float(signal["minimum_volume_ratio_each_bar"])
            or ratio > float(signal["maximum_volume_ratio_each_bar"])
        ):
            return None
        directions.append(direction)
        volume_ratios.append(ratio)
        cumulative_move += body_pips
        impacts.append(abs(body_pips) / ratio)
    if len(set(directions)) != 1:
        return None
    if sum(volume_ratios) > float(signal["maximum_sum_volume_ratio"]):
        return None
    if abs(cumulative_move) < float(signal["minimum_cumulative_move_pips"]):
        return None
    if not (impacts[0] < impacts[1] < impacts[2]):
        return None
    if impacts[2] / impacts[0] < float(signal["minimum_final_to_first_impact_ratio"]):
        return None
    return directions[0]


def _spot_atr14(frame: pd.DataFrame) -> pd.Series:
    previous = frame["close"].shift(1)
    true_range = pd.concat(
        [
            frame["high"] - frame["low"],
            (frame["high"] - previous).abs(),
            (frame["low"] - previous).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return true_range.shift(1).rolling(14, min_periods=14).mean()


def build_candidates(
    spot: pd.DataFrame,
    futures: pd.DataFrame,
    contract: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    signal = contract["signal"]
    geometry = contract["execution_geometry"]
    spot = spot.copy().reset_index(drop=True)
    spot["atr14"] = _spot_atr14(spot)
    spot_by_end = {pd.Timestamp(value): index for index, value in enumerate(spot["end_time"])}
    futures = futures.sort_index().copy()
    sequence_length = int(signal["sequence_bars"])
    rows: list[dict[str, Any]] = []
    candidates = []
    blocked_through = -1
    funnel = {
        "complete_futures_bars": len(futures),
        "contiguous_three_bar_sequences": 0,
        "same_direction_sequences": 0,
        "thin_volume_sequences": 0,
        "minimum_move_sequences": 0,
        "strictly_rising_impact_sequences": 0,
        "synchronized_spot_candidates": 0,
        "independent_candidates": 0,
    }
    previous_end = None
    for _, row in futures.iterrows():
        end_time = pd.Timestamp(row["end_time"])
        if previous_end is None or end_time - previous_end != pd.Timedelta(minutes=15):
            rows = []
        rows.append(row.to_dict())
        rows = rows[-sequence_length:]
        previous_end = end_time
        if len(rows) < sequence_length:
            continue
        funnel["contiguous_three_bar_sequences"] += 1
        raw_directions = [
            1 if float(item["close"]) > float(item["open"]) else -1 if float(item["close"]) < float(item["open"]) else 0
            for item in rows
        ]
        if 0 in raw_directions or len(set(raw_directions)) != 1:
            continue
        funnel["same_direction_sequences"] += 1
        ratios = [float(item["volume_ratio"]) for item in rows]
        if (
            any(
                not math.isfinite(value)
                or value < float(signal["minimum_volume_ratio_each_bar"])
                or value > float(signal["maximum_volume_ratio_each_bar"])
                for value in ratios
            )
            or sum(ratios) > float(signal["maximum_sum_volume_ratio"])
        ):
            continue
        funnel["thin_volume_sequences"] += 1
        bodies = [(float(item["close"]) - float(item["open"])) / PIP for item in rows]
        if abs(sum(bodies)) < float(signal["minimum_cumulative_move_pips"]):
            continue
        funnel["minimum_move_sequences"] += 1
        direction = classify_sequence(rows, signal)
        if direction is None:
            continue
        funnel["strictly_rising_impact_sequences"] += 1
        decision_index = spot_by_end.get(end_time)
        if decision_index is None:
            continue
        entry_index = decision_index + 1
        horizon = int(geometry["maximum_horizon_m15_bars"])
        delay = int(geometry["delay_control_bars"])
        if entry_index <= blocked_through or entry_index + delay + horizon > len(spot):
            continue
        atr = float(spot.at[decision_index, "atr14"])
        if not math.isfinite(atr) or atr <= 0:
            continue
        funnel["synchronized_spot_candidates"] += 1
        stop_pips = max(
            float(geometry["minimum_stop_pips"]),
            float(geometry["atr_stop_multiple"]) * atr / PIP,
        )
        impacts = [abs(body) / ratio for body, ratio in zip(bodies, ratios)]
        candidates.append(
            {
                "event_id": f"RISING_IMPACT_{end_time.isoformat()}",
                "decision_time_utc": end_time.isoformat().replace("+00:00", "Z"),
                "direction": "LONG" if direction > 0 else "SHORT",
                "futures_sequence_direction": "UP" if direction > 0 else "DOWN",
                "cumulative_move_pips": round(sum(bodies), 6),
                "sum_volume_ratio": round(sum(ratios), 6),
                "impact_first": round(impacts[0], 6),
                "impact_second": round(impacts[1], 6),
                "impact_third": round(impacts[2], 6),
                "stop_pips": round(stop_pips, 6),
                "_entry_index": entry_index,
                "_direction": direction,
            }
        )
        blocked_through = entry_index + horizon - 1
    funnel["independent_candidates"] = len(candidates)
    return candidates, funnel


def score_candidates(
    candidates: list[dict[str, Any]],
    spot: pd.DataFrame,
    geometry: dict[str, Any],
) -> list[dict[str, Any]]:
    spot = spot.copy().reset_index(drop=True)
    target_r = float(geometry["target_r"])
    horizon = int(geometry["maximum_horizon_m15_bars"])
    delay = int(geometry["delay_control_bars"])
    cost_pips = float(geometry["fixed_round_trip_cost_pips"])
    scored = []
    for candidate in candidates:
        entry_index = int(candidate["_entry_index"])
        direction = "LONG" if int(candidate["_direction"]) > 0 else "SHORT"
        opposite = "SHORT" if direction == "LONG" else "LONG"
        entry = float(spot.at[entry_index, "open"])
        risk = float(candidate["stop_pips"]) * PIP
        sign = 1.0 if direction == "LONG" else -1.0
        delay_index = entry_index + delay
        delay_entry = float(spot.at[delay_index, "open"])
        event = {key: value for key, value in candidate.items() if not key.startswith("_")}
        event["treatment"] = _outcome(
            spot, entry_index, direction,
            stop=entry - sign * risk, target=entry + sign * target_r * risk,
            risk=risk, horizon=horizon, cost_pips=cost_pips, pip_size=PIP,
        )
        event["opposite_control"] = _outcome(
            spot, entry_index, opposite,
            stop=entry + sign * risk, target=entry - sign * target_r * risk,
            risk=risk, horizon=horizon, cost_pips=cost_pips, pip_size=PIP,
        )
        event["delay_control"] = _outcome(
            spot, delay_index, direction,
            stop=delay_entry - sign * risk, target=delay_entry + sign * target_r * risk,
            risk=risk, horizon=horizon, cost_pips=cost_pips, pip_size=PIP,
        )
        scored.append(event)
    return scored


def run_study(
    spot_manifest: Path,
    cme_manifest: Path,
    contract_path: Path,
    tail_policy_path: Path,
) -> dict[str, Any]:
    contract = read_json(contract_path)
    if contract.get("schema") != "EUR_6E_RISING_PRICE_IMPACT_CONTINUATION_CONTRACT_V1":
        raise ValueError("unsupported rising-price-impact contract")
    tail_policy = read_json(tail_policy_path)
    if (
        tail_policy.get("schema") != "UNIVERSAL_TAIL_RISK_GATE_CONTRACT_V2"
        or tail_policy.get("policy_id") != contract.get("tail_policy_id")
    ):
        raise ValueError("unsupported universal tail-risk policy")
    start = parse_time(contract["population"]["development"][0]) - timedelta(days=30)
    end = parse_time("2026-11-07T00:00:00Z")
    spot_manifest_id = read_json(spot_manifest)["manifest_id"]
    spot = load_spot_m15(
        spot_manifest.parent,
        spot_manifest_id,
        "EUR_USD",
        start=start,
        end=end,
    )
    cme_evidence = read_json(cme_manifest)
    futures = load_futures_m15(
        cme_manifest.parent / "continuous_bars_1m.parquet",
        start=start,
        end=end,
    )
    roll = pd.read_parquet(cme_manifest.parent / "roll_schedule.parquet")
    roll_dates = set(str(value) for value in roll.loc[roll["roll_session"].fillna(False), "session_date"])
    futures["roll_session"] = futures["session_date"].astype(str).isin(roll_dates)
    candidates, funnel = build_candidates(spot, futures, contract)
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
            "spot_manifest_id": spot_manifest_id,
            "cme_manifest_id": cme_evidence["manifest_id"],
        },
        "measurement_caveat": contract["measurement_caveat"],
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
