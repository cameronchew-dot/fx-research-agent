from __future__ import annotations

import bisect
import hashlib
import math
from datetime import timedelta
from pathlib import Path
from statistics import median
from typing import Any

import pyarrow.parquet as pq

from fx_research_agent.family_markov_cme_v2 import (
    family_tokens,
    fit,
    latest_at_or_before,
    load_context,
    metrics,
    read_json,
)
from fx_research_agent.family_meta_label import (
    _parse_time,
    canonical_shortest_horizon,
    chronological_split,
    independent_rows,
    load_evidence,
)


SCHEMA = "UNIVERSAL_FAMILY_GARCH_CME_HTF_REPORT_V1"


def bucket(value: float | None, cuts: tuple[float, ...], labels: tuple[str, ...]) -> str:
    if value is None or not math.isfinite(value):
        return "UNKNOWN"
    for cut, label in zip(cuts, labels):
        if value <= cut:
            return label
    return labels[-1]


def load_cme_frame(parquet_path: Path, first: Any, last: Any):
    table = pq.read_table(
        parquet_path,
        columns=["event_time_utc", "adjusted_open", "adjusted_high", "adjusted_low", "adjusted_close", "volume", "roll_session"],
        filters=[("event_time_utc", ">=", first), ("event_time_utc", "<", last)],
    )
    return table.to_pandas().set_index("event_time_utc").sort_index()


def aggregate_window(frame: Any, start: Any, end: Any) -> dict[str, Any] | None:
    left = frame.index.searchsorted(start, side="left")
    right = frame.index.searchsorted(end, side="left")
    window = frame.iloc[left:right]
    if window.empty:
        return None
    opening = window["adjusted_open"].dropna()
    closing = window["adjusted_close"].dropna()
    high = window["adjusted_high"].max()
    low = window["adjusted_low"].min()
    if opening.empty or closing.empty or not math.isfinite(float(high)) or not math.isfinite(float(low)):
        return None
    return {
        "open": float(opening.iloc[0]), "high": float(high), "low": float(low),
        "close": float(closing.iloc[-1]), "volume": float(window["volume"].fillna(0).sum()),
        "roll_session": bool(window["roll_session"].fillna(False).max()),
    }


def cme_context(frame: Any, when: Any, *, hours: int, baseline_windows: int, maximum_lookback_windows: int) -> dict[str, Any] | None:
    duration = timedelta(hours=hours)
    current = aggregate_window(frame, when - duration, when)
    if current is None:
        return None
    history = []
    for offset in range(1, maximum_lookback_windows + 1):
        end = when - duration * offset
        row = aggregate_window(frame, end - duration, end)
        if row is not None:
            history.append(row)
        if len(history) >= baseline_windows:
            break
    if len(history) < baseline_windows:
        return None
    ranges = [(row["high"] - row["low"]) / 0.0001 for row in history]
    volumes = [row["volume"] for row in history]
    current_range = (current["high"] - current["low"]) / 0.0001
    range_baseline = median(ranges) if ranges else 0.0
    volume_baseline = median(volumes) if volumes else 0.0
    direction_pips = (current["close"] - current["open"]) / 0.0001
    direction_threshold = max(0.8, range_baseline * 0.18)
    direction = "UP" if direction_pips >= direction_threshold else "DOWN" if direction_pips <= -direction_threshold else "FLAT"
    trend_reference = history[min(2, len(history) - 1)]
    trend_pips = (current["close"] - trend_reference["close"]) / 0.0001
    trend = "UP" if trend_pips >= max(2.0, range_baseline * 0.3) else "DOWN" if trend_pips <= -max(2.0, range_baseline * 0.3) else "FLAT"
    spread = current["high"] - current["low"]
    close_location = (current["close"] - current["low"]) / spread if spread > 0 else None
    return {
        "direction": direction,
        "range_ratio": bucket(current_range / range_baseline if range_baseline else None, (0.65, 1.5, float("inf")), ("COMPRESSED", "NORMAL", "EXPANDING")),
        "volume_ratio": bucket(current["volume"] / volume_baseline if volume_baseline else None, (0.55, 1.8, float("inf")), ("THIN", "NORMAL", "HIGH")),
        "close_location": bucket(close_location, (0.33, 0.67, float("inf")), ("LOWER", "MIDDLE", "UPPER")),
        "trend_3bar": trend, "roll_session": current["roll_session"] or any(row["roll_session"] for row in history[:3]),
    }


def context_tokens(row: dict[str, Any]) -> list[str]:
    garch = row["htf_garch"]
    cme = row["htf_cme"]
    percentile = garch.get("volatility_percentile_past_only")
    persistence = (garch.get("alpha") or 0.0) + (garch.get("beta") or 0.0)
    percentile_bucket = bucket(float(percentile) if percentile is not None else None, (0.25, 0.75, 0.9, float("inf")), ("LOW", "NORMAL", "HIGH", "EXTREME"))
    persistence_bucket = bucket(float(persistence), (0.9, 0.97, float("inf")), ("LOW", "NORMAL", "HIGH"))
    return [
        f"garch_state={garch.get('volatility_state')}", f"garch_percentile={percentile_bucket}",
        f"garch_persistence={persistence_bucket}", f"cme_direction={cme.get('direction')}",
        f"cme_range={cme.get('range_ratio')}", f"cme_volume={cme.get('volume_ratio')}",
        f"cme_close_location={cme.get('close_location')}", f"cme_trend_3bar={cme.get('trend_3bar')}",
        f"cme_roll={cme.get('roll_session')}",
        f"joint_volatility={garch.get('volatility_state')}|{cme.get('range_ratio')}",
        f"signal_cme_direction={row.get('direction')}|{cme.get('direction')}",
    ]


def run_study(evidence_manifest: Path, context_manifest: Path, cme_manifest: Path, contract_path: Path) -> dict[str, Any]:
    contract = read_json(contract_path)
    if contract.get("schema") not in {"UNIVERSAL_FAMILY_GARCH_CME_HTF_CONTRACT_V1", "UNIVERSAL_FAMILY_GARCH_CME_HTF_CONTRACT_V1_1"}:
        raise ValueError("unsupported HTF contract")
    evidence, raw = load_evidence(evidence_manifest)
    context_evidence, context_rows = load_context(context_manifest)
    cme = read_json(cme_manifest)
    if cme.get("schema") != "FX_MARKET_DATA_EXPORT_V1" or cme.get("instrument") != "6E" or cme.get("provider_provenance", {}).get("derivation_algorithm") != "CME_FX_CAUSAL_CONTINUOUS_V1":
        raise ValueError("unsupported CME evidence")
    canonical, canonical_audit = canonical_shortest_horizon(raw)
    independent, independence_audit = independent_rows(canonical)
    timeframes = set(contract["population"]["base_timeframes"])
    garch_by_tf: dict[str, tuple[list[Any], list[dict[str, Any]]]] = {}
    for timeframe in sorted(timeframes):
        rows = sorted((row for row in context_rows if row.get("source") == "GARCH_WALK_FORWARD" and row.get("granularity") == timeframe), key=lambda row: row["availability_time_utc"])
        garch_by_tf[timeframe] = ([_parse_time(row["availability_time_utc"]) for row in rows], rows)
    eligible = []
    for row in independent:
        timeframe = str(row.get("base_tf") or "").upper()
        times, _ = garch_by_tf.get(timeframe, ([], []))
        when = _parse_time(row["decision_time_utc"])
        if times and times[0] <= when <= times[-1]:
            eligible.append(row)
    first = min(_parse_time(row["decision_time_utc"]) for row in eligible) - timedelta(days=21)
    last = max(_parse_time(row["decision_time_utc"]) for row in eligible) + timedelta(minutes=1)
    cme_path = cme_manifest.parent / "continuous_bars_1m.parquet"
    frame = load_cme_frame(cme_path, first, last)
    joined, cache = [], {}
    hours = contract["features"]["trailing_window_hours"]
    baseline_windows = int(contract["features"]["baseline_windows"])
    maximum_lookback_windows = int(contract["features"].get("maximum_lookback_windows", baseline_windows))
    for row in eligible:
        timeframe = str(row["base_tf"]).upper()
        when = _parse_time(row["decision_time_utc"])
        times, states = garch_by_tf[timeframe]
        garch = latest_at_or_before(times, states, when)
        key = (timeframe, when)
        if key not in cache:
            cache[key] = cme_context(
                frame, when, hours=int(hours[timeframe]), baseline_windows=baseline_windows,
                maximum_lookback_windows=maximum_lookback_windows,
            )
        if garch and cache[key]:
            joined.append({**row, "htf_garch": garch, "htf_cme": cache[key]})
    split = contract["chronological_split"]
    splits, split_audit = chronological_split(joined, train_fraction=float(split["train_fraction"]), validation_fraction=float(split["validation_fraction"]), minimum_family_rows=int(contract["population"]["minimum_independent_rows_per_family"]))
    baseline_model = fit(splits["train"], family_tokens, contract)
    combined_model = fit(splits["train"], lambda row: family_tokens(row) + context_tokens(row), contract)
    baseline = metrics(baseline_model, splits["validation"])
    combined = metrics(combined_model, splits["validation"])
    deltas = {
        "auc_vs_family": round((combined["auc"] or 0) - (baseline["auc"] or 0), 6),
        "brier_improvement_vs_family": round(baseline["brier"] - combined["brier"], 6),
        "top_quintile_net_r_lift_vs_family": round(combined["top_quintile_average_net_r"] - baseline["top_quintile_average_net_r"], 6),
    }
    gates = contract["development_gates"]
    checks = {
        "minimum_validation_rows": len(splits["validation"]) >= int(gates["minimum_validation_rows"]),
        "minimum_auc_lift": deltas["auc_vs_family"] >= float(gates["minimum_auc_lift_vs_family"]),
        "minimum_brier_improvement": deltas["brier_improvement_vs_family"] >= float(gates["minimum_brier_improvement_vs_family"]),
        "minimum_top_quintile_net_r_lift": deltas["top_quintile_net_r_lift_vs_family"] >= float(gates["minimum_top_quintile_net_r_lift_vs_family"]),
    }
    confirmation_ids = sorted(str(row["candidate_id"]) for row in splits["confirmation"])
    passed = all(checks.values())
    return {
        "schema": SCHEMA, "study_id": contract["study_id"],
        "status": "DEVELOPMENT_SURVIVOR_AWAITING_CONFIRMATION" if passed else "DEVELOPMENT_REJECTED",
        "reason": "ALL_PREDECLARED_DEVELOPMENT_GATES_PASSED" if passed else "ONE_OR_MORE_PREDECLARED_DEVELOPMENT_GATES_FAILED",
        "sources": {"family_manifest_id": evidence["manifest_id"], "context_manifest_id": context_evidence["manifest_id"], "cme_manifest_id": cme["manifest_id"]},
        "population": {"raw_rows": len(raw), **canonical_audit, **independence_audit, "eligible_htf_rows": len(eligible), "joined_rows": len(joined), **split_audit, "train_rows": len(splits["train"]), "validation_rows": len(splits["validation"]), "sealed_confirmation_rows": len(splits["confirmation"])},
        "validation_metrics": {"family_baseline": baseline, "family_plus_garch_cme": combined},
        "incremental_deltas": deltas, "development_gate_checks": checks,
        "methodology": {"confirmation_outcomes_evaluated": False, "confirmation_id_sha256": hashlib.sha256("\n".join(confirmation_ids).encode()).hexdigest(), "completed_context_only": True},
        "authority": {"research_only": True, "finding_activates_strategy": False, "lifecycle_or_execution_changed": False},
    }
