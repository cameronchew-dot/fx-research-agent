from __future__ import annotations

import hashlib
import json
import math
from collections import defaultdict
from datetime import timedelta
from pathlib import Path
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo

from fx_research_agent.bond_spread_catchup import (
    load_h1,
    robust_z,
    score_candidates,
    summarize,
    true_range,
    validation_gate_v2,
)
from fx_research_agent.fred_release_calendar import sha256_bytes
from fx_research_agent.london_fix_inventory_reversal import parse_time, read_json
from fx_research_agent.tail_risk import tail_risk_metrics


SCHEMA = "EUR_POST_NEWS_RATES_FX_DISAGREEMENT_REPORT_V1"
PIP = 0.0001


def load_calendar(manifest_path: Path, expected_release_ids: list[int]):
    manifest = read_json(manifest_path)
    if manifest.get("schema") != "FX_SCHEDULED_RELEASE_CALENDAR_MANIFEST_V1":
        raise ValueError("unsupported release calendar manifest")
    path = manifest_path.parent / str(manifest.get("data_file") or "")
    payload = path.read_bytes()
    if sha256_bytes(payload) != manifest.get("data_sha256"):
        raise ValueError("release calendar hash mismatch")
    calendar = json.loads(payload)
    if calendar.get("schema") != "FX_SCHEDULED_RELEASE_CALENDAR_V1":
        raise ValueError("unsupported release calendar")
    if sorted(int(value) for value in manifest.get("release_ids") or []) != sorted(
        expected_release_ids
    ):
        raise ValueError("release calendar family mismatch")
    return manifest, calendar


def synchronize(spot: Any, germany: Any, us: Any):
    common = spot.index.intersection(germany.index).intersection(us.index)
    joined = spot.loc[common, ["open", "high", "low", "close"]].copy()
    joined.columns = [f"spot_{column}" for column in joined.columns]
    for prefix, source in (("de", germany), ("us", us)):
        for column in ("open", "close"):
            joined[f"{prefix}_{column}"] = source.loc[common, column].astype(float)
    joined["spot_atr"] = true_range(spot).rolling(14, min_periods=14).mean().reindex(common)
    return joined.dropna()


def build_candidates(
    frame: Any,
    calendar: dict[str, Any],
    contract: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    zone = ZoneInfo(contract["population"]["timezone"])
    signal = contract["signal"]
    geometry = contract["execution_geometry"]
    baseline_count = int(signal["same_new_york_local_hour_baseline_observations"])
    spread_by_timestamp: dict[Any, tuple[float, float]] = {}
    history: list[float] = []
    for timestamp, row in frame.iterrows():
        if timestamp.tz_convert(zone).hour != 8:
            continue
        de_return = 100.0 * math.log(float(row["de_close"]) / float(row["de_open"]))
        us_return = 100.0 * math.log(float(row["us_close"]) / float(row["us_open"]))
        spread = de_return - us_return
        z_score = robust_z(spread, history[-baseline_count:]) if len(history) >= baseline_count else None
        if z_score is not None:
            spread_by_timestamp[timestamp] = (spread, z_score)
        history.append(spread)

    funnel = {
        "scheduled_grouped_release_events": len(calendar.get("events") or []),
        "synchronized_event_hours": 0,
        "baseline_ready_event_hours": 0,
        "substantive_rates_response_events": 0,
        "substantive_spot_response_events": 0,
        "rates_fx_disagreement_events": 0,
        "independent_candidates": 0,
    }
    candidates = []
    blocked_until = None
    for event in calendar.get("events") or []:
        scheduled = parse_time(event["scheduled_at_utc"])
        event_bar = scheduled.replace(minute=0, second=0, microsecond=0)
        if event_bar not in frame.index:
            continue
        position = frame.index.get_loc(event_bar)
        if not isinstance(position, int) or position + 1 >= len(frame):
            continue
        funnel["synchronized_event_hours"] += 1
        rates = spread_by_timestamp.get(event_bar)
        if rates is None:
            continue
        funnel["baseline_ready_event_hours"] += 1
        spread, z_score = rates
        if (
            abs(spread) < float(signal["absolute_rates_proxy_move_pct_minimum"])
            or abs(z_score) < float(signal["robust_z_minimum_absolute"])
        ):
            continue
        funnel["substantive_rates_response_events"] += 1
        row = frame.iloc[position]
        spot_move_pips = (float(row["spot_close"]) - float(row["spot_open"])) / PIP
        if abs(spot_move_pips) < float(signal["absolute_spot_initial_move_pips_minimum"]):
            continue
        funnel["substantive_spot_response_events"] += 1
        spread_direction = 1 if spread > 0 else -1
        spot_direction = 1 if spot_move_pips > 0 else -1
        if spot_direction != spread_direction:
            continue
        funnel["rates_fx_disagreement_events"] += 1
        decision_time = event_bar + timedelta(hours=1)
        if blocked_until is not None and decision_time < blocked_until:
            continue
        trade_direction = -spread_direction
        stop_pips = max(
            float(geometry["minimum_stop_pips"]),
            float(geometry["atr_stop_multiple"]) * float(row["spot_atr"]) / PIP,
        )
        candidates.append(
            {
                "event_id": f"POST_NEWS_RATES_FX_{decision_time.isoformat()}",
                "scheduled_at_utc": event["scheduled_at_utc"],
                "decision_time_utc": decision_time.isoformat().replace("+00:00", "Z"),
                "release_ids": event["release_ids"],
                "release_names": event["release_names"],
                "direction": "LONG" if trade_direction > 0 else "SHORT",
                "rates_proxy_move_pct": round(spread, 6),
                "rates_proxy_robust_z": round(z_score, 6),
                "spot_initial_move_pips": round(spot_move_pips, 4),
                "stop_pips": round(stop_pips, 4),
                "_entry_position": position + 1,
                "_direction": trade_direction,
            }
        )
        blocked_until = decision_time + timedelta(
            hours=int(geometry["maximum_horizon_h1_bars"])
        )
    funnel["independent_candidates"] = len(candidates)
    return candidates, funnel


def run_study(
    spot_manifest: Path,
    germany_manifest: Path,
    us_manifest: Path,
    calendar_manifest: Path,
    contract_path: Path,
    tail_policy_path: Path,
) -> dict[str, Any]:
    contract = read_json(contract_path)
    if contract.get("schema") != "EUR_POST_NEWS_RATES_FX_DISAGREEMENT_CONTRACT_V1":
        raise ValueError("unsupported post-news contract")
    tail_policy = read_json(tail_policy_path)
    if (
        tail_policy.get("schema") != "UNIVERSAL_TAIL_RISK_GATE_CONTRACT_V2"
        or tail_policy.get("policy_id") != contract.get("tail_policy_id")
    ):
        raise ValueError("unsupported universal tail-risk policy")
    calendar_evidence, calendar = load_calendar(
        calendar_manifest, [int(value) for value in contract["calendar"]["release_ids"]]
    )
    spot_evidence, spot = load_h1(spot_manifest, "EUR_USD")
    germany_evidence, germany = load_h1(germany_manifest, "DE10YB_EUR")
    us_evidence, us = load_h1(us_manifest, "USB10Y_USD")
    frame = synchronize(spot, germany, us)
    candidates, funnel = build_candidates(frame, calendar, contract)
    development_start, development_end = [
        parse_time(value) for value in contract["population"]["development"]
    ]
    validation_start, validation_end = [
        parse_time(value) for value in contract["population"]["validation"]
    ]
    confirmation_start = parse_time(contract["population"]["sealed_confirmation_start"])
    development_candidates = [
        event for event in candidates
        if development_start <= parse_time(event["decision_time_utc"]) < development_end
    ]
    validation_candidates = [
        event for event in candidates
        if validation_start <= parse_time(event["decision_time_utc"]) < validation_end
    ]
    confirmation_ids = sorted(
        event["event_id"] for event in candidates
        if parse_time(event["decision_time_utc"]) >= confirmation_start
    )
    development = score_candidates(
        development_candidates, frame, contract["execution_geometry"]
    )
    metrics = {
        key: summarize(development, key)
        for key in ("treatment", "opposite_control", "delay_control")
    }
    month_policy = tail_policy["eligible_month_tail"]
    sequence_policy = tail_policy["event_sequence_tail"]
    tails = {
        key: tail_risk_metrics(
            development,
            key,
            minimum_events_per_month=int(month_policy["minimum_events_per_month"]),
            rolling_event_window=int(sequence_policy["rolling_event_window"]),
        )
        for key in ("treatment", "opposite_control", "delay_control")
    }
    development_gates = dict(contract["review_gates"])
    development_gates["minimum_events"] = development_gates["minimum_development_events"]
    checks = validation_gate_v2(
        metrics["treatment"],
        metrics["opposite_control"],
        metrics["delay_control"],
        development_gates,
        tails["treatment"],
        tail_policy,
    )
    validation_metrics = None
    validation_checks = None
    if all(checks.values()):
        validation = score_candidates(
            validation_candidates, frame, contract["execution_geometry"]
        )
        validation_metrics = {
            key: summarize(validation, key)
            for key in ("treatment", "opposite_control", "delay_control")
        }
        validation_tails = {
            key: tail_risk_metrics(
                validation,
                key,
                minimum_events_per_month=int(month_policy["minimum_events_per_month"]),
                rolling_event_window=int(sequence_policy["rolling_event_window"]),
            )
            for key in ("treatment", "opposite_control", "delay_control")
        }
        validation_gates = dict(contract["review_gates"])
        validation_gates["minimum_events"] = validation_gates["minimum_validation_events"]
        validation_checks = validation_gate_v2(
            validation_metrics["treatment"],
            validation_metrics["opposite_control"],
            validation_metrics["delay_control"],
            validation_gates,
            validation_tails["treatment"],
            tail_policy,
        )
    return {
        "schema": SCHEMA,
        "study_id": contract["study_id"],
        "status": (
            "VALIDATION_SURVIVOR_AWAITING_CONFIRMATION_REVIEW"
            if validation_checks and all(validation_checks.values())
            else "DEVELOPMENT_REJECTED"
            if not all(checks.values())
            else "VALIDATION_REJECTED"
        ),
        "sources": {
            "spot_manifest_id": spot_evidence["manifest_id"],
            "germany_manifest_id": germany_evidence["manifest_id"],
            "us_manifest_id": us_evidence["manifest_id"],
            "calendar_sha256": calendar_evidence["data_sha256"],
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
