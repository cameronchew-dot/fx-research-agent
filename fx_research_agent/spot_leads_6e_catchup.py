from __future__ import annotations

import hashlib
import math
from collections import defaultdict
from datetime import timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

from fx_research_agent.bond_spread_catchup import (
    robust_z,
    summarize,
    validation_gate_v2,
)
from fx_research_agent.futures_context_research import (
    _outcome,
    load_futures_m15,
    load_spot_m15,
)
from fx_research_agent.london_fix_inventory_reversal import parse_time, read_json
from fx_research_agent.tail_risk import tail_risk_metrics


SCHEMA = "EUR_SPOT_LEADS_6E_CATCHUP_REPORT_V1"
PIP = 0.0001


def qualifies_feature(feature: dict[str, float], signal: dict[str, Any]) -> int | None:
    residual = float(feature["residual_pct"])
    spot_return = float(feature["spot_return_pct"])
    volume_ratio = float(feature["futures_volume_ratio"])
    if (
        abs(residual) < float(signal["absolute_residual_pct_minimum"])
        or abs(float(feature["residual_robust_z"]))
        < float(signal["robust_z_minimum_absolute"])
        or abs(spot_return) < float(signal["absolute_spot_return_pct_minimum"])
        or spot_return * residual <= 0
        or volume_ratio < float(signal["minimum_6e_volume_ratio"])
        or volume_ratio > float(signal["maximum_6e_volume_ratio"])
    ):
        return None
    return 1 if residual > 0 else -1


def _futures_atr14(frame: pd.DataFrame) -> pd.Series:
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
    zone = ZoneInfo("America/New_York")
    spot = spot.copy().set_index("end_time", drop=False).sort_index()
    futures = futures.copy().sort_index()
    futures["atr14"] = _futures_atr14(futures)
    futures["time"] = futures["end_time"] - pd.Timedelta(minutes=15)
    common = spot.index.intersection(futures.index).sort_values()
    joined = pd.DataFrame(index=common)
    joined["spot_close"] = spot.loc[common, "close"].astype(float)
    for column in (
        "open", "high", "low", "close", "volume_ratio", "source_minutes",
        "roll_session", "atr14",
    ):
        joined[f"futures_{column}"] = futures.loc[common, column]
    futures_position = {
        pd.Timestamp(value): index
        for index, value in enumerate(futures["end_time"])
    }
    lookback = int(signal["return_lookback_m15_bars"])
    baseline_count = int(signal["same_new_york_quarter_hour_baseline_observations"])
    residual_history: dict[tuple[int, int], list[float]] = defaultdict(list)
    features: list[dict[str, float] | None] = []
    funnel = {
        "synchronized_complete_m15_bars": len(joined),
        "contiguous_return_windows": 0,
        "baseline_ready_bars": 0,
        "raw_and_standardized_dislocation_bars": 0,
        "spot_impulse_agreement_bars": 0,
        "thin_6e_participation_bars": 0,
        "independent_candidates": 0,
    }
    for position, (timestamp, row) in enumerate(joined.iterrows()):
        feature = None
        prior_position = position - lookback
        if prior_position >= 0:
            prior_timestamp = joined.index[prior_position]
            prior = joined.iloc[prior_position]
            if (
                timestamp - prior_timestamp == pd.Timedelta(minutes=15 * lookback)
                and not bool(row["futures_roll_session"])
                and not bool(prior["futures_roll_session"])
                and int(row["futures_source_minutes"]) >= int(signal["minimum_6e_source_minutes"])
            ):
                funnel["contiguous_return_windows"] += 1
                spot_return = 100.0 * math.log(float(row["spot_close"]) / float(prior["spot_close"]))
                futures_return = 100.0 * math.log(float(row["futures_close"]) / float(prior["futures_close"]))
                residual = spot_return - futures_return
                local = timestamp.tz_convert(zone)
                key = (local.hour, local.minute)
                history = residual_history[key]
                z_score = robust_z(residual, history[-baseline_count:]) if len(history) >= baseline_count else None
                if z_score is not None and math.isfinite(float(row["futures_volume_ratio"])):
                    funnel["baseline_ready_bars"] += 1
                    feature = {
                        "spot_return_pct": spot_return,
                        "futures_return_pct": futures_return,
                        "residual_pct": residual,
                        "residual_robust_z": z_score,
                        "futures_volume_ratio": float(row["futures_volume_ratio"]),
                        "futures_atr_pips": float(row["futures_atr14"]) / PIP,
                    }
                history.append(residual)
        features.append(feature)

    candidates = []
    blocked_through = -1
    horizon = int(geometry["maximum_horizon_m15_bars"])
    delay = int(geometry["delay_control_bars"])
    for position, feature in enumerate(features):
        if feature is None:
            continue
        if (
            abs(float(feature["residual_pct"])) < float(signal["absolute_residual_pct_minimum"])
            or abs(float(feature["residual_robust_z"])) < float(signal["robust_z_minimum_absolute"])
        ):
            continue
        funnel["raw_and_standardized_dislocation_bars"] += 1
        if (
            abs(float(feature["spot_return_pct"])) < float(signal["absolute_spot_return_pct_minimum"])
            or float(feature["spot_return_pct"]) * float(feature["residual_pct"]) <= 0
        ):
            continue
        funnel["spot_impulse_agreement_bars"] += 1
        direction = qualifies_feature(feature, signal)
        if direction is None:
            continue
        funnel["thin_6e_participation_bars"] += 1
        timestamp = joined.index[position]
        decision_futures_position = futures_position[timestamp]
        entry_index = decision_futures_position + 1
        if entry_index <= blocked_through or entry_index + delay + horizon > len(futures):
            continue
        atr_pips = float(feature["futures_atr_pips"])
        if not math.isfinite(atr_pips) or atr_pips <= 0:
            continue
        stop_pips = max(
            float(geometry["minimum_stop_pips"]),
            float(geometry["atr_stop_multiple"]) * atr_pips,
        )
        candidates.append(
            {
                "event_id": f"SPOT_LEADS_6E_{timestamp.isoformat()}",
                "decision_time_utc": timestamp.isoformat().replace("+00:00", "Z"),
                "direction": "LONG" if direction > 0 else "SHORT",
                "spot_return_pct": round(float(feature["spot_return_pct"]), 6),
                "futures_return_pct": round(float(feature["futures_return_pct"]), 6),
                "residual_pct": round(float(feature["residual_pct"]), 6),
                "residual_robust_z": round(float(feature["residual_robust_z"]), 6),
                "futures_volume_ratio": round(float(feature["futures_volume_ratio"]), 6),
                "futures_atr_pips": round(atr_pips, 6),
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
    futures: pd.DataFrame,
    geometry: dict[str, Any],
) -> list[dict[str, Any]]:
    frame = futures.copy().reset_index(drop=True)
    frame["time"] = frame["end_time"] - pd.Timedelta(minutes=15)
    target_r = float(geometry["target_r"])
    horizon = int(geometry["maximum_horizon_m15_bars"])
    delay = int(geometry["delay_control_bars"])
    cost_pips = float(geometry["fixed_round_trip_cost_pips"])
    scored = []
    for candidate in candidates:
        entry_index = int(candidate["_entry_index"])
        direction = "LONG" if int(candidate["_direction"]) > 0 else "SHORT"
        opposite = "SHORT" if direction == "LONG" else "LONG"
        entry = float(frame.at[entry_index, "open"])
        risk = float(candidate["stop_pips"]) * PIP
        sign = 1.0 if direction == "LONG" else -1.0
        delay_index = entry_index + delay
        delay_entry = float(frame.at[delay_index, "open"])
        event = {key: value for key, value in candidate.items() if not key.startswith("_")}
        event["treatment"] = _outcome(
            frame, entry_index, direction,
            stop=entry - sign * risk, target=entry + sign * target_r * risk,
            risk=risk, horizon=horizon, cost_pips=cost_pips, pip_size=PIP,
        )
        event["opposite_control"] = _outcome(
            frame, entry_index, opposite,
            stop=entry + sign * risk, target=entry - sign * target_r * risk,
            risk=risk, horizon=horizon, cost_pips=cost_pips, pip_size=PIP,
        )
        event["delay_control"] = _outcome(
            frame, delay_index, direction,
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
    if contract.get("schema") != "EUR_SPOT_LEADS_6E_CATCHUP_CONTRACT_V1":
        raise ValueError("unsupported spot-leads-6E contract")
    tail_policy = read_json(tail_policy_path)
    if (
        tail_policy.get("schema") != "UNIVERSAL_TAIL_RISK_GATE_CONTRACT_V2"
        or tail_policy.get("policy_id") != contract.get("tail_policy_id")
    ):
        raise ValueError("unsupported universal tail-risk policy")
    start = parse_time(contract["population"]["development"][0]) - timedelta(days=30)
    end = parse_time("2026-11-07T00:00:00Z")
    spot_manifest_id = read_json(spot_manifest)["manifest_id"]
    spot = load_spot_m15(spot_manifest.parent, spot_manifest_id, "EUR_USD", start=start, end=end)
    cme_evidence = read_json(cme_manifest)
    futures = load_futures_m15(cme_manifest.parent / "continuous_bars_1m.parquet", start=start, end=end)
    roll = pd.read_parquet(cme_manifest.parent / "roll_schedule.parquet")
    roll_dates = set(str(value) for value in roll.loc[roll["roll_session"].fillna(False), "session_date"])
    futures["roll_session"] = futures["session_date"].astype(str).isin(roll_dates)
    futures = futures[futures["source_minutes"] >= int(contract["signal"]["minimum_6e_source_minutes"])].copy()
    candidates, funnel = build_candidates(spot, futures, contract)
    dev_start, dev_end = [parse_time(value) for value in contract["population"]["development"]]
    val_start, val_end = [parse_time(value) for value in contract["population"]["validation"]]
    confirmation_start = parse_time(contract["population"]["sealed_confirmation_start"])
    development_candidates = [event for event in candidates if dev_start <= parse_time(event["decision_time_utc"]) < dev_end]
    validation_candidates = [event for event in candidates if val_start <= parse_time(event["decision_time_utc"]) < val_end]
    confirmation_ids = sorted(event["event_id"] for event in candidates if parse_time(event["decision_time_utc"]) >= confirmation_start)
    development = score_candidates(development_candidates, futures, contract["execution_geometry"])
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
        validation = score_candidates(validation_candidates, futures, contract["execution_geometry"])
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
        "sources": {"spot_manifest_id": spot_manifest_id, "cme_manifest_id": cme_evidence["manifest_id"]},
        "research_instrument": contract["research_instrument"],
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
            "transfer_to_oanda_spot_prohibited": True,
        },
    }
