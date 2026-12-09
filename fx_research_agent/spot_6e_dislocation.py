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

from fx_research_agent.bond_spread_catchup import (
    robust_z,
    score_candidates,
    summarize,
    validation_gate_v2,
)
from fx_research_agent.cme_absorption_reversal import aggregate_spot_m15
from fx_research_agent.london_fix_inventory_reversal import (
    load_spot,
    parse_time,
    read_json,
)
from fx_research_agent.tail_risk import tail_risk_metrics


SCHEMA = "EUR_SPOT_6E_DISLOCATION_REPAIR_REPORT_V1"


def load_cme_m15(cme_manifest_path: Path, first: Any, last: Any):
    manifest = read_json(cme_manifest_path)
    if (
        manifest.get("schema") != "FX_MARKET_DATA_EXPORT_V1"
        or manifest.get("instrument") != "6E"
        or (manifest.get("provider_provenance") or {}).get(
            "derivation_algorithm"
        ) != "CME_FX_CAUSAL_CONTINUOUS_V1"
    ):
        raise ValueError("unsupported causal CME evidence")
    path = cme_manifest_path.parent / "continuous_bars_1m.parquet"
    table = pq.read_table(
        path,
        columns=[
            "event_time_utc",
            "adjusted_open",
            "adjusted_high",
            "adjusted_low",
            "adjusted_close",
            "volume",
            "roll_session",
        ],
        filters=[
            ("event_time_utc", ">=", first),
            ("event_time_utc", "<", last),
        ],
    )
    frame = table.to_pandas().set_index("event_time_utc").sort_index()
    bars = frame.resample("15min", label="left", closed="left").agg(
        {
            "adjusted_open": "first",
            "adjusted_high": "max",
            "adjusted_low": "min",
            "adjusted_close": "last",
            "volume": "sum",
            "roll_session": "max",
        }
    )
    counts = frame["adjusted_close"].resample(
        "15min", label="left", closed="left"
    ).count()
    return manifest, bars[counts >= 10].dropna(
        subset=[
            "adjusted_open",
            "adjusted_high",
            "adjusted_low",
            "adjusted_close",
        ]
    )


def spot_true_range(frame: Any):
    previous_close = frame["close"].shift(1)
    return (
        (frame["high"] - frame["low"]).to_frame("intrabar")
        .join((frame["high"] - previous_close).abs().rename("up_gap"))
        .join((frame["low"] - previous_close).abs().rename("down_gap"))
        .max(axis=1)
    )


def synchronize(spot_m5: Any, cme_m15: Any):
    spot = aggregate_spot_m15(spot_m5)
    common = spot.index.intersection(cme_m15.index)
    joined = spot.loc[common, ["open", "high", "low", "close"]].copy()
    joined.columns = [f"spot_{column}" for column in joined.columns]
    joined["spot_atr"] = (
        spot_true_range(spot).rolling(14, min_periods=14).mean().reindex(common)
    )
    joined["cme_close"] = cme_m15.loc[common, "adjusted_close"].astype(float)
    joined["cme_volume"] = cme_m15.loc[common, "volume"].astype(float)
    joined["roll_session"] = cme_m15.loc[common, "roll_session"].astype(bool)
    return joined.dropna()


def build_candidates(
    frame: Any,
    contract: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    zone = ZoneInfo("America/New_York")
    signal = contract["signal"]
    geometry = contract["execution_geometry"]
    lookback = int(signal["return_lookback_m15_bars"])
    baseline_count = int(
        signal["same_new_york_quarter_hour_baseline_observations"]
    )
    residual_history: dict[tuple[int, int], list[float]] = defaultdict(list)
    volume_history: dict[tuple[int, int], list[float]] = defaultdict(list)
    feature_rows = []
    funnel = {
        "synchronized_complete_m15_bars": len(frame),
        "contiguous_return_windows": 0,
        "baseline_ready_bars": 0,
        "raw_and_standardized_dislocation_bars": 0,
        "futures_impulse_agreement_bars": 0,
        "elevated_participation_bars": 0,
        "independent_candidates": 0,
    }
    for position, (timestamp, row) in enumerate(frame.iterrows()):
        feature = None
        prior_position = position - lookback
        if prior_position >= 0:
            prior_timestamp = frame.index[prior_position]
            if (
                timestamp - prior_timestamp == timedelta(minutes=15 * lookback)
                and not bool(row["roll_session"])
                and not bool(frame.iloc[prior_position]["roll_session"])
            ):
                funnel["contiguous_return_windows"] += 1
                prior = frame.iloc[prior_position]
                spot_return = 100.0 * math.log(
                    float(row["spot_close"]) / float(prior["spot_close"])
                )
                cme_return = 100.0 * math.log(
                    float(row["cme_close"]) / float(prior["cme_close"])
                )
                residual = cme_return - spot_return
                local = timestamp.tz_convert(zone)
                key = (local.hour, local.minute)
                residuals = residual_history[key]
                volumes = volume_history[key]
                z_score = (
                    robust_z(residual, residuals[-baseline_count:])
                    if len(residuals) >= baseline_count else None
                )
                volume_baseline = (
                    median(volumes[-baseline_count:])
                    if len(volumes) >= baseline_count else None
                )
                if z_score is not None and volume_baseline and volume_baseline > 0:
                    funnel["baseline_ready_bars"] += 1
                    feature = {
                        "spot_return_pct": spot_return,
                        "cme_return_pct": cme_return,
                        "residual_pct": residual,
                        "residual_robust_z": z_score,
                        "volume_ratio": float(row["cme_volume"]) / volume_baseline,
                        "spot_atr_pips": float(row["spot_atr"]) / 0.0001,
                    }
                residuals.append(residual)
                if float(row["cme_volume"]) > 0:
                    volumes.append(float(row["cme_volume"]))
        feature_rows.append(feature)

    candidates = []
    blocked_until = None
    for position, feature in enumerate(feature_rows[:-1]):
        if feature is None:
            continue
        residual = float(feature["residual_pct"])
        cme_return = float(feature["cme_return_pct"])
        if (
            abs(residual) < float(signal["absolute_residual_pct_minimum"])
            or abs(float(feature["residual_robust_z"]))
            < float(signal["robust_z_minimum_absolute"])
        ):
            continue
        funnel["raw_and_standardized_dislocation_bars"] += 1
        if (
            abs(cme_return) < float(signal["absolute_6e_return_pct_minimum"])
            or cme_return * residual <= 0
        ):
            continue
        funnel["futures_impulse_agreement_bars"] += 1
        if float(feature["volume_ratio"]) < float(
            signal["6e_volume_ratio_minimum"]
        ):
            continue
        funnel["elevated_participation_bars"] += 1
        timestamp = frame.index[position]
        if blocked_until is not None and timestamp < blocked_until:
            continue
        direction = 1 if residual > 0 else -1
        stop_pips = max(
            float(geometry["minimum_stop_pips"]),
            float(geometry["atr_stop_multiple"])
            * float(feature["spot_atr_pips"]),
        )
        candidates.append(
            {
                "event_id": f"SPOT_6E_DISLOCATION_{timestamp.isoformat()}",
                "decision_time_utc": timestamp.isoformat().replace("+00:00", "Z"),
                "direction": "LONG" if direction > 0 else "SHORT",
                "spot_return_pct": round(float(feature["spot_return_pct"]), 6),
                "cme_return_pct": round(cme_return, 6),
                "residual_pct": round(residual, 6),
                "residual_robust_z": round(float(feature["residual_robust_z"]), 6),
                "cme_volume_ratio": round(float(feature["volume_ratio"]), 6),
                "spot_atr_pips": round(float(feature["spot_atr_pips"]), 4),
                "stop_pips": round(stop_pips, 4),
                "_entry_position": position + 1,
                "_direction": direction,
            }
        )
        blocked_until = timestamp + timedelta(
            minutes=15 * int(geometry["maximum_horizon_m15_bars"])
        )
    funnel["independent_candidates"] = len(candidates)
    return candidates, funnel


def run_study(
    spot_manifest: Path,
    cme_manifest: Path,
    contract_path: Path,
    tail_policy_path: Path,
) -> dict[str, Any]:
    contract = read_json(contract_path)
    if contract.get("schema") != "EUR_SPOT_6E_DISLOCATION_REPAIR_CONTRACT_V1":
        raise ValueError("unsupported spot-6E dislocation contract")
    tail_policy = read_json(tail_policy_path)
    if (
        tail_policy.get("schema") != "UNIVERSAL_TAIL_RISK_GATE_CONTRACT_V2"
        or tail_policy.get("policy_id") != contract.get("tail_policy_id")
    ):
        raise ValueError("unsupported universal tail-risk policy")
    spot_evidence, spot_m5 = load_spot(spot_manifest)
    cme_evidence, cme_m15 = load_cme_m15(
        cme_manifest,
        spot_m5.index.min().to_pydatetime(),
        (spot_m5.index.max() + timedelta(days=1)).to_pydatetime(),
    )
    frame = synchronize(spot_m5, cme_m15)
    candidates, funnel = build_candidates(frame, contract)
    development_start, development_end = [
        parse_time(value) for value in contract["population"]["development"]
    ]
    validation_start, validation_end = [
        parse_time(value) for value in contract["population"]["validation"]
    ]
    confirmation_start = parse_time(
        contract["population"]["sealed_confirmation_start"]
    )
    development_candidates = [
        event for event in candidates
        if development_start <= parse_time(event["decision_time_utc"])
        < development_end
    ]
    validation_candidates = [
        event for event in candidates
        if validation_start <= parse_time(event["decision_time_utc"])
        < validation_end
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
    month_policy = tail_policy["eligible_month_tail"]
    sequence_policy = tail_policy["event_sequence_tail"]
    development_tail = {
        key: tail_risk_metrics(
            development,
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
    development_gates = dict(contract["review_gates"])
    development_gates["minimum_events"] = development_gates[
        "minimum_development_events"
    ]
    development_checks = validation_gate_v2(
        development_metrics["treatment"],
        development_metrics["opposite_control"],
        development_metrics["delay_control"],
        development_gates,
        development_tail["treatment"],
        tail_policy,
    )
    validation_metrics = None
    validation_tail = None
    validation_checks = None
    if all(development_checks.values()):
        validation = score_candidates(
            validation_candidates, frame, contract["execution_geometry"]
        )
        validation_metrics = {
            key: summarize(validation, key)
            for key in ("treatment", "opposite_control", "delay_control")
        }
        validation_tail = {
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
        validation_gates = dict(contract["review_gates"])
        validation_gates["minimum_events"] = validation_gates[
            "minimum_validation_events"
        ]
        validation_checks = validation_gate_v2(
            validation_metrics["treatment"],
            validation_metrics["opposite_control"],
            validation_metrics["delay_control"],
            validation_gates,
            validation_tail["treatment"],
            tail_policy,
        )
    return {
        "schema": SCHEMA,
        "study_id": contract["study_id"],
        "tail_policy_id": tail_policy["policy_id"],
        "status": (
            "VALIDATION_SURVIVOR_AWAITING_CONFIRMATION_REVIEW"
            if validation_checks and all(validation_checks.values())
            else "DEVELOPMENT_REJECTED"
            if not all(development_checks.values())
            else "VALIDATION_REJECTED"
        ),
        "sources": {
            "spot_manifest_id": spot_evidence["manifest_id"],
            "cme_manifest_id": cme_evidence["manifest_id"],
        },
        "trigger_funnel": funnel,
        "population": {
            "all_triggered_events": len(candidates),
            "development_events": len(development_candidates),
            "validation_events_available": len(validation_candidates),
            "sealed_confirmation_event_count": len(confirmation_ids),
        },
        "development_metrics": development_metrics,
        "development_tail_metrics": development_tail,
        "development_gate_checks": development_checks,
        "validation_metrics": validation_metrics,
        "validation_tail_metrics": validation_tail,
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
            "confirmation_requires_separate_human_review": True,
            "lifecycle_or_execution_changed": False,
        },
    }
