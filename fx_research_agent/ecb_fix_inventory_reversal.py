from __future__ import annotations

import hashlib
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo

import pyarrow.parquet as pq

from fx_research_agent.bond_spread_catchup import (
    score_candidates,
    summarize,
    validation_gate_v2,
)
from fx_research_agent.london_fix_inventory_reversal import (
    frame_slice,
    load_spot,
    parse_time,
    read_json,
)
from fx_research_agent.tail_risk import tail_risk_metrics


SCHEMA = "EUR_ECB_FIX_INVENTORY_REVERSAL_REPORT_V1"
PIP = 0.0001


def local_boundary(local_date: Any, value: str, zone: ZoneInfo) -> datetime:
    hour, minute = [int(part) for part in value.split(":")]
    return datetime.combine(local_date, time(hour, minute), zone).astimezone(
        timezone.utc
    )


def load_cme(cme_manifest_path: Path, first: datetime, last: datetime):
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
            "adjusted_close",
            "volume",
            "roll_session",
        ],
        filters=[
            ("event_time_utc", ">=", first),
            ("event_time_utc", "<", last),
        ],
    )
    return manifest, table.to_pandas().set_index("event_time_utc").sort_index()


def build_candidates(
    spot: Any,
    cme: Any,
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
        "eligible_weekdays": 0,
        "complete_pre_fix_windows": 0,
        "baseline_ready_days": 0,
        "large_displacement_days": 0,
        "cme_participation_agreement_days": 0,
        "confirmed_reversal_days": 0,
        "independent_candidates": 0,
    }
    for local_date in local_dates:
        if local_date.weekday() >= 5:
            continue
        funnel["eligible_weekdays"] += 1
        pre_start = local_boundary(
            local_date, signal["pre_fix_window_local"][0], zone
        )
        fix = local_boundary(
            local_date, signal["reference_determination_time_local"], zone
        )
        confirm_end = local_boundary(
            local_date, signal["confirmation_window_local"][1], zone
        )
        pre = frame_slice(spot, pre_start, fix)
        cme_pre = frame_slice(cme, pre_start, fix)
        if (
            len(pre) < int(signal["minimum_complete_pre_fix_m5_bars"])
            or cme_pre.empty
            or bool(cme_pre["roll_session"].fillna(False).any())
        ):
            continue
        funnel["complete_pre_fix_windows"] += 1
        open_price = float(pre.iloc[0]["open"])
        fix_close = float(pre.iloc[-1]["close"])
        displacement = (fix_close - open_price) / PIP
        cme_open = float(cme_pre["adjusted_open"].dropna().iloc[0])
        cme_close = float(cme_pre["adjusted_close"].dropna().iloc[-1])
        cme_direction = 1 if cme_close > cme_open else -1 if cme_close < cme_open else 0
        cme_volume = float(cme_pre["volume"].fillna(0).sum())
        if (
            len(displacement_history) >= int(signal["minimum_prior_ecb_days"])
            and len(volume_history) >= int(signal["minimum_prior_ecb_days"])
        ):
            funnel["baseline_ready_days"] += 1
            displacement_baseline = median(
                displacement_history[-int(signal["minimum_prior_ecb_days"]):]
            )
            volume_baseline = median(
                volume_history[-int(signal["minimum_prior_ecb_days"]):]
            )
            threshold = max(
                float(signal["spot_displacement_minimum_pips"]),
                float(
                    signal[
                        "spot_displacement_minimum_prior_20_median_multiple"
                    ]
                ) * displacement_baseline,
            )
            direction = 1 if displacement > 0 else -1
            if abs(displacement) >= threshold:
                funnel["large_displacement_days"] += 1
                cme_agrees = cme_direction == direction
                volume_ratio = (
                    cme_volume / volume_baseline if volume_baseline > 0 else 0.0
                )
                if (
                    volume_ratio >= float(signal["cme_6e_volume_ratio_minimum"])
                    and (
                        not signal["cme_spot_direction_agreement_required"]
                        or cme_agrees
                    )
                ):
                    funnel["cme_participation_agreement_days"] += 1
                    confirmation = frame_slice(spot, fix, confirm_end)
                    confirmation_time = None
                    for timestamp, bar in confirmation.iterrows():
                        body_pips = (
                            float(bar["close"]) - float(bar["open"])
                        ) / PIP
                        retracement = direction * (
                            fix_close - float(bar["close"])
                        ) / max(abs(displacement) * PIP, 1e-12)
                        if (
                            direction * body_pips
                            <= -float(
                                signal["confirmation_opposing_body_minimum_pips"]
                            )
                            and retracement
                            >= float(
                                signal["confirmation_minimum_retracement_fraction"]
                            )
                        ):
                            confirmation_time = timestamp
                            break
                    if confirmation_time is not None:
                        location = spot.index.get_indexer([confirmation_time])[0]
                        if location >= 0 and location + 1 < len(spot):
                            entry_position = location + 1
                            entry = float(spot.iloc[entry_position]["open"])
                            trade_direction = -direction
                            extreme = (
                                float(pre["high"].max())
                                if direction > 0
                                else float(pre["low"].min())
                            )
                            stop_price = extreme + direction * float(
                                geometry["extreme_buffer_pips"]
                            ) * PIP
                            stop_pips = max(
                                float(geometry["minimum_stop_pips"]),
                                abs(entry - stop_price) / PIP,
                            )
                            candidates.append(
                                {
                                    "event_id": f"ECB_FIX_{local_date.isoformat()}",
                                    "decision_time_utc": confirmation_time.isoformat().replace("+00:00", "Z"),
                                    "local_date": local_date.isoformat(),
                                    "direction": "LONG" if trade_direction > 0 else "SHORT",
                                    "pre_fix_displacement_pips": round(displacement, 4),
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


def run_study(
    spot_manifest: Path,
    cme_manifest: Path,
    contract_path: Path,
    tail_policy_path: Path,
) -> dict[str, Any]:
    contract = read_json(contract_path)
    if contract.get("schema") != "EUR_ECB_FIX_INVENTORY_REVERSAL_CONTRACT_V1":
        raise ValueError("unsupported ECB-fix contract")
    tail_policy = read_json(tail_policy_path)
    if (
        tail_policy.get("schema") != "UNIVERSAL_TAIL_RISK_GATE_CONTRACT_V2"
        or tail_policy.get("policy_id") != contract.get("tail_policy_id")
    ):
        raise ValueError("unsupported universal tail-risk policy")
    spot_evidence, spot = load_spot(spot_manifest)
    cme_evidence, cme = load_cme(
        cme_manifest,
        spot.index.min().to_pydatetime(),
        (spot.index.max() + timedelta(days=1)).to_pydatetime(),
    )
    candidates, funnel = build_candidates(spot, cme, contract)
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
        development_candidates, spot, contract["execution_geometry"]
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
            validation_candidates, spot, contract["execution_geometry"]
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
