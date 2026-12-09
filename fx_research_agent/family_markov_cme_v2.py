from __future__ import annotations

import bisect
import gzip
import hashlib
import json
import math
import random
from pathlib import Path
from typing import Any, Callable

import pyarrow.parquet as pq

from fx_research_agent.family_meta_label import (
    _auc,
    _parse_time,
    canonical_shortest_horizon,
    chronological_split,
    independent_rows,
    load_evidence,
)


SCHEMA = "UNIVERSAL_FAMILY_MARKOV_CME_REPORT_V2"


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected JSON object: {path}")
    return value


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_context(manifest_path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    manifest = read_json(manifest_path)
    if manifest.get("schema") != "EUR_FAMILY_CONTEXT_V2_FEATURE_EVIDENCE_V1":
        raise ValueError("unsupported context feature evidence")
    if manifest.get("authority") != "RESEARCH_ONLY_POINT_IN_TIME_CONTEXT_NO_OUTCOMES":
        raise ValueError("context evidence authority mismatch")
    safety = manifest.get("safety") or {}
    if safety.get("outcomes_included") is not False or safety.get("account_state_included") is not False:
        raise ValueError("unsafe context feature evidence")
    data_path = manifest_path.parent / str(manifest.get("data_file") or "")
    if not data_path.is_file() or sha256(data_path) != manifest.get("data_sha256"):
        raise ValueError("context feature evidence hash mismatch")
    rows = []
    with gzip.open(data_path, "rt", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                rows.append(json.loads(line))
    if len(rows) != int((manifest.get("population") or {}).get("row_count") or -1):
        raise ValueError("context feature row count mismatch")
    return manifest, rows


def _bucket(value: float | None, cuts: tuple[float, ...], labels: tuple[str, ...]) -> str:
    if value is None or not math.isfinite(value):
        return "UNKNOWN"
    for cut, label in zip(cuts, labels):
        if value <= cut:
            return label
    return labels[-1]


def cme_completed_15m(parquet_path: Path, first: Any, last: Any) -> tuple[list[Any], list[dict[str, Any]]]:
    import pandas as pd

    table = pq.read_table(
        parquet_path,
        columns=["event_time_utc", "adjusted_open", "adjusted_high", "adjusted_low", "adjusted_close", "volume", "roll_session"],
        filters=[("event_time_utc", ">=", first), ("event_time_utc", "<=", last)],
    )
    frame = table.to_pandas().set_index("event_time_utc").sort_index()
    bars = frame.resample("15min", label="right", closed="left").agg({
        "adjusted_open": "first", "adjusted_high": "max", "adjusted_low": "min",
        "adjusted_close": "last", "volume": "sum", "roll_session": "max",
    }).dropna(subset=["adjusted_open", "adjusted_close"])
    bars["range_pips"] = (bars["adjusted_high"] - bars["adjusted_low"]) / 0.0001
    bars["direction_pips"] = (bars["adjusted_close"] - bars["adjusted_open"]) / 0.0001
    bars["range_ratio"] = bars["range_pips"] / bars["range_pips"].rolling(32).median().shift(1)
    bars["volume_ratio"] = bars["volume"] / bars["volume"].rolling(32).median().shift(1)
    denominator = bars["adjusted_high"] - bars["adjusted_low"]
    bars["close_location"] = (bars["adjusted_close"] - bars["adjusted_low"]) / denominator.where(denominator > 0)
    bars["trend_60m_pips"] = (bars["adjusted_close"] - bars["adjusted_close"].shift(4)) / 0.0001
    times, rows = [], []
    for timestamp, row in bars.iloc[32:].iterrows():
        times.append(timestamp.to_pydatetime())
        direction = "UP" if row.direction_pips >= 0.8 else "DOWN" if row.direction_pips <= -0.8 else "FLAT"
        trend = "UP" if row.trend_60m_pips >= 2.0 else "DOWN" if row.trend_60m_pips <= -2.0 else "FLAT"
        rows.append({
            "direction": direction,
            "range_ratio": _bucket(float(row.range_ratio), (0.65, 1.5, float("inf")), ("COMPRESSED", "NORMAL", "EXPANDING")),
            "volume_ratio": _bucket(float(row.volume_ratio), (0.55, 1.8, float("inf")), ("THIN", "NORMAL", "HIGH")),
            "close_location": _bucket(float(row.close_location), (0.33, 0.67, float("inf")), ("LOWER", "MIDDLE", "UPPER")),
            "trend_60m": trend, "roll_session": bool(row.roll_session),
        })
    return times, rows


def latest_at_or_before(times: list[Any], rows: list[dict[str, Any]], when: Any) -> dict[str, Any] | None:
    index = bisect.bisect_right(times, when) - 1
    return rows[index] if index >= 0 else None


def family_tokens(row: dict[str, Any]) -> list[str]:
    return [
        f"family={row.get('family')}", f"setup={row.get('family')}|{row.get('candidate_type')}",
        f"family_direction={row.get('family')}|{row.get('direction')}",
        f"tf_horizon={row.get('base_tf')}|{row.get('horizon_bars')}",
    ]


def context_tokens(row: dict[str, Any]) -> list[str]:
    markov = row["v2_markov"]
    cme = row["v2_cme"]
    return [
        f"markov_direction={markov.get('direction_state')}",
        f"markov_volatility={markov.get('volatility_state')}",
        f"markov_volume={markov.get('volume_state')}",
        f"cme_direction={cme.get('direction')}", f"cme_range={cme.get('range_ratio')}",
        f"cme_volume={cme.get('volume_ratio')}", f"cme_close_location={cme.get('close_location')}",
        f"cme_trend_60m={cme.get('trend_60m')}", f"cme_roll={cme.get('roll_session')}",
        f"joint_direction={markov.get('direction_state')}|{cme.get('direction')}",
        f"joint_volatility={markov.get('volatility_state')}|{cme.get('range_ratio')}",
    ]


def sigmoid(value: float) -> float:
    if value >= 0:
        return 1.0 / (1.0 + math.exp(-min(value, 35.0)))
    exp_value = math.exp(max(value, -35.0))
    return exp_value / (1.0 + exp_value)


def fit(rows: list[dict[str, Any]], tokens: Callable[[dict[str, Any]], list[str]], contract: dict[str, Any]) -> dict[str, Any]:
    vocabulary: dict[str, int] = {}
    encoded = []
    for row in rows:
        ids = [vocabulary.setdefault(token, len(vocabulary)) for token in tokens(row)]
        encoded.append((ids, 1.0 if float(row["net_r_close"]) > 0 else 0.0))
    weights = [0.0] * len(vocabulary)
    rate0 = float(contract["training"]["learning_rate"])
    l2 = float(contract["training"]["l2"])
    rng = random.Random(int(contract["training"]["seed"]))
    positive = sum(label for _, label in encoded) / max(1, len(encoded))
    intercept = math.log(max(1e-6, positive) / max(1e-6, 1 - positive))
    order = list(range(len(encoded)))
    for epoch in range(int(contract["training"]["epochs"])):
        rng.shuffle(order)
        rate = rate0 / math.sqrt(epoch + 1)
        for index in order:
            ids, label = encoded[index]
            error = label - sigmoid(intercept + sum(weights[item] for item in ids))
            intercept += rate * error
            for item in ids:
                weights[item] += rate * (error - l2 * weights[item])
    return {"vocabulary": vocabulary, "weights": weights, "intercept": intercept, "tokens": tokens}


def metrics(model: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
    scores, labels = [], []
    for row in rows:
        score = model["intercept"]
        for token in model["tokens"](row):
            item = model["vocabulary"].get(token)
            if item is not None:
                score += model["weights"][item]
        scores.append(sigmoid(score)); labels.append(1 if float(row["net_r_close"]) > 0 else 0)
    brier = sum((score - label) ** 2 for score, label in zip(scores, labels)) / max(1, len(rows))
    ranked = sorted(zip(scores, rows), key=lambda item: item[0], reverse=True)
    top = [row for _, row in ranked[:max(1, len(ranked) // 5)]]
    return {
        "count": len(rows), "auc": round(_auc(labels, scores), 6) if _auc(labels, scores) is not None else None,
        "brier": round(brier, 6),
        "average_net_r": round(sum(float(row["net_r_close"]) for row in rows) / max(1, len(rows)), 6),
        "top_quintile_count": len(top),
        "top_quintile_average_net_r": round(sum(float(row["net_r_close"]) for row in top) / max(1, len(top)), 6),
    }


def run_study(evidence_manifest: Path, context_manifest: Path, cme_manifest: Path, contract_path: Path) -> dict[str, Any]:
    contract = read_json(contract_path)
    if contract.get("schema") != "UNIVERSAL_FAMILY_MARKOV_CME_CONTRACT_V2":
        raise ValueError("unsupported V2 contract")
    evidence, raw = load_evidence(evidence_manifest)
    context_manifest_data, context_rows = load_context(context_manifest)
    cme = read_json(cme_manifest)
    if cme.get("schema") != "FX_MARKET_DATA_EXPORT_V1" or cme.get("instrument") != "6E":
        raise ValueError("unsupported CME evidence")
    cme_path = cme_manifest.parent / "continuous_bars_1m.parquet"
    if cme.get("provider_provenance", {}).get("derivation_algorithm") != "CME_FX_CAUSAL_CONTINUOUS_V1":
        raise ValueError("CME evidence is not causal continuous")
    canonical, canonical_audit = canonical_shortest_horizon(raw)
    independent, independence_audit = independent_rows(canonical)
    markov = sorted((row for row in context_rows if row.get("source") == "MARKOV_M15"), key=lambda row: row["availability_time_utc"])
    markov_times = [_parse_time(row["availability_time_utc"]) for row in markov]
    eligible = [row for row in independent if str(row.get("base_tf")).upper() == "M15" and markov_times[0] <= _parse_time(row["decision_time_utc"]) <= markov_times[-1]]
    first = min(_parse_time(row["decision_time_utc"]) for row in eligible)
    last = max(_parse_time(row["decision_time_utc"]) for row in eligible)
    cme_times, cme_rows = cme_completed_15m(cme_path, first, last)
    joined = []
    for row in eligible:
        when = _parse_time(row["decision_time_utc"])
        markov_row = latest_at_or_before(markov_times, markov, when)
        cme_row = latest_at_or_before(cme_times, cme_rows, when)
        if markov_row and cme_row:
            joined.append({**row, "v2_markov": markov_row, "v2_cme": cme_row})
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
        "sources": {"family_manifest_id": evidence["manifest_id"], "context_manifest_id": context_manifest_data["manifest_id"], "cme_manifest_id": cme["manifest_id"]},
        "population": {"raw_rows": len(raw), **canonical_audit, **independence_audit, "joined_rows": len(joined), **split_audit, "train_rows": len(splits["train"]), "validation_rows": len(splits["validation"]), "sealed_confirmation_rows": len(splits["confirmation"])},
        "validation_metrics": {"family_baseline": baseline, "family_plus_markov_cme": combined},
        "incremental_deltas": deltas, "development_gate_checks": checks,
        "methodology": {"confirmation_outcomes_evaluated": False, "confirmation_id_sha256": hashlib.sha256("\n".join(confirmation_ids).encode()).hexdigest(), "completed_context_only": True},
        "authority": {"research_only": True, "finding_activates_strategy": False, "lifecycle_or_execution_changed": False},
    }
