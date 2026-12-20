from __future__ import annotations

import json
import math
import statistics
from collections import defaultdict
from datetime import timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from .campaign_reviews import latest_campaign_review
from .cme_open_interest_research import _daily_bars, _load_bars, _trade_outcome
from .market_data import resolve_payload_path, validate_manifest
from .storage import canonical_json


SOURCE = "FORWARD_CME_BEARISH_PRICE_OI_BUILD_AFTER_PREDECLARATION_V2"
CONTINUOUS_CLASS = "CME_FX_CONTINUOUS_BARS"
OPEN_INTEREST_CLASS = "CME_FX_CAUSAL_DAILY_OPEN_INTEREST_STATE"


def _utc(value: Any) -> pd.Timestamp:
    stamp = pd.Timestamp(value)
    if stamp.tzinfo is None:
        stamp = stamp.tz_localize("UTC")
    return stamp.tz_convert("UTC")


def _utc_text(value: Any) -> str:
    return _utc(value).isoformat().replace("+00:00", "Z")


def _summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    values = [float(row["net_r"]) for row in rows]
    months: dict[str, list[float]] = defaultdict(list)
    for row, value in zip(rows, values):
        months[str(row["decision_time_utc"])[:7]].append(value)
    month_averages = [statistics.fmean(month) for month in months.values()]
    return {
        "priced_episode_count": len(values),
        "positive_net_r_count": sum(value > 0 for value in values),
        "positive_net_r_rate": (
            round(sum(value > 0 for value in values) / len(values), 6)
            if values
            else None
        ),
        "average_net_r": round(statistics.fmean(values), 6) if values else None,
        "median_net_r": round(statistics.median(values), 6) if values else None,
        "minimum_net_r": round(min(values), 6) if values else None,
        "maximum_net_r": round(max(values), 6) if values else None,
        "calendar_month_count": len(months),
        "worst_month_average_net_r": (
            round(min(month_averages), 6) if month_averages else None
        ),
        "small_sample": len(values) < 40,
    }


def _manifest_rows(connection, instrument: str, data_class: str) -> list[dict[str, Any]]:
    matches = []
    for row in connection.execute(
        "SELECT payload_json, registered_at_utc FROM market_data_manifests "
        "WHERE usable_for_testing=1 ORDER BY registered_at_utc, manifest_id"
    ).fetchall():
        payload = json.loads(row["payload_json"])
        if (
            str(payload.get("instrument")) == instrument
            and data_class in {str(value) for value in payload.get("data_classes", [])}
        ):
            matches.append({**payload, "registered_at_utc": row["registered_at_utc"]})
    return matches


def _latest_manifest(connection, instrument: str, data_class: str) -> dict[str, Any]:
    matches = _manifest_rows(connection, instrument, data_class)
    if not matches:
        raise ValueError(f"no usable {data_class} manifest for {instrument}")
    return max(
        matches,
        key=lambda item: (
            str(item["window_end_utc"]),
            str(item["registered_at_utc"]),
            str(item["manifest_id"]),
        ),
    )


def _resolve_derived_manifest(data_root: Path, registered: dict[str, Any]) -> Path:
    manifest_id = str(registered["manifest_id"])
    instrument = str(registered["instrument"])
    if manifest_id.startswith(f"CME_FX_CAUSAL_{instrument}_"):
        build_id = manifest_id.removeprefix(f"CME_FX_CAUSAL_{instrument}_")
        candidate = (
            data_root
            / "derived"
            / "databento_continuous"
            / instrument
            / build_id
            / f"{instrument.lower()}.causal-continuous.market.manifest.json"
        )
    elif manifest_id.startswith(f"CME_FX_CAUSAL_OI_{instrument}_"):
        build_id = manifest_id.removeprefix(f"CME_FX_CAUSAL_OI_{instrument}_")
        candidate = (
            data_root
            / "derived"
            / "cme_open_interest_state"
            / instrument
            / build_id
            / f"{instrument.lower()}.causal-open-interest-state.market.manifest.json"
        )
    else:
        raise ValueError(f"unsupported derived CME manifest identity: {manifest_id}")
    if not candidate.is_file():
        raise ValueError(f"immutable derived CME manifest is unavailable: {manifest_id}")
    validated = validate_manifest(candidate)
    comparison = {key: value for key, value in registered.items() if key != "registered_at_utc"}
    if canonical_json(validated) != canonical_json(comparison):
        raise ValueError(f"registered CME manifest differs from immutable source: {manifest_id}")
    return candidate


def _output_path(manifest_path: Path, data_class: str) -> Path:
    manifest = validate_manifest(manifest_path)
    payload_path = resolve_payload_path(manifest_path, manifest)
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    outputs = {
        str(item["data_class"]): item
        for item in payload.get("outputs", [])
        if isinstance(item, dict) and item.get("data_class")
    }
    if data_class not in outputs:
        raise ValueError(f"derived CME payload is missing {data_class}")
    output = manifest_path.parent / str(outputs[data_class]["path"])
    if not output.is_file():
        raise ValueError(f"derived CME output is missing: {output}")
    return output


def load_forward_inputs(
    connection,
    market_inbox_dir: Path,
    instrument: str,
    *,
    start_utc: str,
    end_utc: str,
) -> dict[str, Any]:
    data_root = market_inbox_dir.parent
    continuous = _latest_manifest(connection, instrument, CONTINUOUS_CLASS)
    open_interest = _latest_manifest(connection, instrument, OPEN_INTEREST_CLASS)
    continuous_path = _resolve_derived_manifest(data_root, continuous)
    open_interest_path = _resolve_derived_manifest(data_root, open_interest)
    bars_path = _output_path(continuous_path, CONTINUOUS_CLASS)
    oi_path = _output_path(open_interest_path, OPEN_INTEREST_CLASS)
    bars = _load_bars(
        bars_path,
        _utc(start_utc) - pd.Timedelta(days=90),
        _utc(end_utc) + pd.Timedelta(minutes=1),
    )
    open_interest_state = pd.read_parquet(oi_path)
    return {
        "bars": bars,
        "open_interest_state": open_interest_state,
        "manifest_ids": [continuous["manifest_id"], open_interest["manifest_id"]],
        "snapshot_end_utc": min(
            str(continuous["window_end_utc"]), str(open_interest["window_end_utc"])
        ),
    }


def evaluate_forward_rows(
    bars: pd.DataFrame,
    open_interest_state: pd.DataFrame,
    campaign: dict[str, Any],
    *,
    approval_time_utc: str,
    evaluated_at_utc: str,
) -> dict[str, Any]:
    specification = campaign["exact_specification"]
    cutoff = max(
        _utc(approval_time_utc),
        _utc(campaign["population"]["decision_time_start_exclusive"]),
        _utc(specification["frozen_at_utc"]),
    )
    evaluated_at = _utc(evaluated_at_utc)
    daily = _daily_bars(bars)
    session_dates = list(daily.index)
    session_ordinal = {value: index for index, value in enumerate(session_dates)}
    oi = open_interest_state.copy().sort_values("entry_session_open_utc")
    oi["entry_session_open_utc"] = pd.to_datetime(
        oi["entry_session_open_utc"], utc=True
    )
    oi["current_available_at_utc"] = pd.to_datetime(
        oi["current_available_at_utc"], utc=True
    )
    oi["prior_60_median_abs_change"] = (
        pd.to_numeric(oi["absolute_open_interest_change"], errors="coerce")
        .shift(1)
        .rolling(60, min_periods=60)
        .median()
    )
    target_r = float(specification["target_r"])
    horizon = int(specification["maximum_horizon_sessions"])
    price_cost = float(specification["cost_model"]["round_trip_price_cost"])
    threshold = 0.5
    records: dict[str, list[dict[str, Any]]] = defaultdict(list)
    exclusions: dict[str, int] = defaultdict(int)
    raw_signal_counts: dict[str, int] = defaultdict(int)
    last_final_ordinal = {"TREATMENT": -1, "MATCHED_CONTROL": -1}

    for row in oi.itertuples(index=False):
        decision_time = _utc(row.entry_session_open_utc)
        if decision_time <= cutoff:
            exclusions["PREDECLARATION_DECISION"] += 1
            continue
        if decision_time > evaluated_at:
            exclusions["DECISION_AFTER_EVALUATION_CUTOFF"] += 1
            continue
        if _utc(row.current_available_at_utc) >= decision_time:
            raise ValueError("causal open-interest state violates the decision cutoff")
        signal_date = row.signal_session_date
        entry_date = row.entry_session_date
        if signal_date not in daily.index or entry_date not in session_ordinal:
            exclusions["MISSING_SIGNAL_OR_ENTRY_SESSION"] += 1
            continue
        signal = daily.loc[signal_date]
        atr = float(signal["prior_atr20"])
        oi_baseline = float(row.prior_60_median_abs_change)
        if not math.isfinite(atr) or atr <= 0:
            exclusions["INSUFFICIENT_PRIOR_ATR20"] += 1
            continue
        if not math.isfinite(oi_baseline) or oi_baseline <= 0:
            exclusions["INSUFFICIENT_PRIOR_60_OI_BASELINE"] += 1
            continue
        price_move = float(signal["session_move"])
        if price_move > -threshold * atr:
            continue
        oi_change = float(row.open_interest_change)
        treatment = oi_change >= threshold * oi_baseline
        cohort = "TREATMENT" if treatment else "MATCHED_CONTROL"
        raw_signal_counts[cohort] += 1
        entry_ordinal = session_ordinal[entry_date]
        final_ordinal = entry_ordinal + horizon - 1
        if entry_ordinal <= last_final_ordinal[cohort]:
            exclusions[f"{cohort}_OVERLAPPING_HORIZON"] += 1
            continue
        if final_ordinal >= len(session_dates):
            exclusions[f"{cohort}_UNRESOLVED_HORIZON"] += 1
            continue
        outcome_dates = set(session_dates[entry_ordinal : final_ordinal + 1])
        outcome_bars = bars[bars["session_date"].isin(outcome_dates)].sort_values(
            "event_time_utc"
        )
        if outcome_bars.empty or _utc(outcome_bars.iloc[-1]["event_time_utc"]) > evaluated_at:
            exclusions[f"{cohort}_UNRESOLVED_HORIZON"] += 1
            continue
        common = {
            "event_id": (
                f"{campaign['campaign_id']}:{entry_date}:"
                f"{'RISING_OI' if treatment else 'NO_RISING_OI'}"
            ),
            "decision_time_utc": _utc_text(decision_time),
            "signal_session_date": str(signal_date),
            "entry_session_date": str(entry_date),
            "selected_symbol": str(row.selected_symbol),
            "session_move": round(price_move, 8),
            "prior_atr20": round(atr, 8),
            "price_move_atr": round(price_move / atr, 8),
            "open_interest_change": round(oi_change, 4),
            "prior_60_median_abs_oi_change": round(oi_baseline, 4),
            "oi_change_baseline_ratio": round(oi_change / oi_baseline, 8),
            "open_interest_available_at_utc": _utc_text(row.current_available_at_utc),
        }
        short = _trade_outcome(outcome_bars, "SHORT", atr, target_r, price_cost)
        if treatment:
            opposite = _trade_outcome(outcome_bars, "LONG", atr, target_r, price_cost)
            records["TREATMENT"].append({**common, **short})
            records["OPPOSITE_DIRECTION_SAME_EVENT"].append({**common, **opposite})
        else:
            records["MATCHED_LARGE_DOWN_SESSION_WITHOUT_RISING_OI_CONFIRMATION"].append(
                {**common, **short}
            )
        last_final_ordinal[cohort] = final_ordinal

    labels = (
        "TREATMENT",
        "OPPOSITE_DIRECTION_SAME_EVENT",
        "MATCHED_LARGE_DOWN_SESSION_WITHOUT_RISING_OI_CONFIRMATION",
    )
    summaries = {label: _summary(records.get(label, [])) for label in labels}
    treatment_average = summaries["TREATMENT"]["average_net_r"]
    lifts = {
        label: (
            round(float(treatment_average) - float(summaries[label]["average_net_r"]), 6)
            if treatment_average is not None
            and summaries[label]["average_net_r"] is not None
            else None
        )
        for label in labels
        if label != "TREATMENT"
    }
    minimum = int(
        campaign["review_gates"]["minimum_resolved_independent_treatment_episodes"]
    )
    minimum_months = int(campaign["review_gates"]["minimum_calendar_months"])
    sample_gates_met = (
        summaries["TREATMENT"]["priced_episode_count"] >= minimum
        and summaries["TREATMENT"]["calendar_month_count"] >= minimum_months
        and summaries["OPPOSITE_DIRECTION_SAME_EVENT"]["priced_episode_count"]
        == summaries["TREATMENT"]["priced_episode_count"]
        and summaries[
            "MATCHED_LARGE_DOWN_SESSION_WITHOUT_RISING_OI_CONFIRMATION"
        ]["priced_episode_count"]
        > 0
    )
    success_gates_met = (
        sample_gates_met
        and treatment_average is not None
        and float(treatment_average) > 0
        and summaries["TREATMENT"]["median_net_r"] is not None
        and float(summaries["TREATMENT"]["median_net_r"]) >= 0
        and all(value is not None and value > 0 for value in lifts.values())
    )
    return {
        "records": dict(records),
        "summaries": summaries,
        "average_net_r_lift_over_controls": lifts,
        "exclusions": dict(sorted(exclusions.items())),
        "raw_signal_counts": dict(sorted(raw_signal_counts.items())),
        "sample_gates_met": sample_gates_met,
        "success_gates_met": success_gates_met,
        "gate_outcome": (
            "PASS" if success_gates_met else "FAIL" if sample_gates_met else "PENDING"
        ),
        "review_status": (
            "READY_FOR_HUMAN_REVIEW" if sample_gates_met else "ACCRUING_NO_CONCLUSION"
        ),
        "decision_cutoff_utc": _utc_text(cutoff),
        "cost_model_application": "FROZEN_ALL_IN_ROUND_TRIP_PRICE_COST",
    }


def build_cme_bearish_oi_evaluation(
    connection,
    campaign: dict[str, Any],
    experiment: dict[str, Any],
    market_inbox_dir: Path,
    *,
    evaluated_at_utc: str,
) -> dict[str, Any]:
    approval_time = str(experiment["approved_at_utc"])
    requested_end = _utc_text(evaluated_at_utc)
    inputs = load_forward_inputs(
        connection,
        market_inbox_dir,
        str(campaign["instrument"]),
        start_utc=str(campaign["population"]["decision_time_start_exclusive"]),
        end_utc=requested_end,
    )
    effective_end = min(_utc(requested_end), _utc(inputs["snapshot_end_utc"]))
    result = evaluate_forward_rows(
        inputs["bars"],
        inputs["open_interest_state"],
        campaign,
        approval_time_utc=approval_time,
        evaluated_at_utc=_utc_text(effective_end),
    )
    report = {
        "outcome_source": SOURCE,
        "treatment": result["summaries"]["TREATMENT"],
        "controls": {
            key: value
            for key, value in result["summaries"].items()
            if key != "TREATMENT"
        },
        "average_net_r_lift_over_controls": result[
            "average_net_r_lift_over_controls"
        ],
        "exclusions": result["exclusions"],
        "raw_signal_counts": result["raw_signal_counts"],
        "sample_gates_met": result["sample_gates_met"],
        "success_gates_met": result["success_gates_met"],
        "gate_outcome": result["gate_outcome"],
        "result_interpretation": result["review_status"],
        "decision_cutoff_utc": result["decision_cutoff_utc"],
        "cost_model": campaign["exact_specification"]["cost_model"],
        "cost_model_application": result["cost_model_application"],
    }
    review = latest_campaign_review(connection, campaign["campaign_id"])
    treatment_count = result["summaries"]["TREATMENT"]["priced_episode_count"]
    return {
        "schema": "FX_RESEARCH_EXPERIMENT_EVALUATION_V1",
        "campaign_id": campaign["campaign_id"],
        "experiment_id": experiment["experiment_id"],
        "campaign_payload_hash": experiment["campaign_payload_hash"],
        "predeclared_at_utc": experiment["approved_at_utc"],
        "evaluated_at_utc": _utc_text(effective_end),
        "evidence_cutoff_utc": _utc_text(effective_end),
        "confirmatory_cutover_policy": "NEW_CAMPAIGN_REQUIRED_AFTER_FORWARD_REVIEW",
        "campaign_review": review,
        "confirmatory_cutover_at_utc": None,
        "legacy_preapproval_evidence_excluded": True,
        "evidence_manifest_ids": [],
        "market_data_manifest_ids": inputs["manifest_ids"],
        "eligible_candidate_count_before_episode_deduplication": result[
            "raw_signal_counts"
        ].get("TREATMENT", 0),
        "unique_episode_id_count": treatment_count,
        "independent_episode_count": treatment_count,
        "independence_policy": campaign["independence_unit"]["unit"],
        "outcome_sources_pooled": False,
        "source_reports": [report],
        "confirmatory_independent_episode_count": 0,
        "confirmatory_source_reports": [],
        "review_status": result["review_status"],
        "automatic_promotion_allowed": False,
        "downstream_authority": "NONE",
    }
