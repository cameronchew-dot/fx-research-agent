from __future__ import annotations

import gzip
import hashlib
import json
import math
import random
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable


SCHEMA = "UNIVERSAL_FAMILY_META_LABEL_REPORT_V1"
EVIDENCE_SCHEMA = "EUR_FAMILY_META_LABEL_EVIDENCE_V1"
TIMEFRAME_MINUTES = {"M1": 1, "M5": 5, "M15": 15, "M30": 30, "H1": 60, "H4": 240, "D": 1440, "D1": 1440}


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected JSON object: {path}")
    return value


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _parse_time(value: Any) -> datetime:
    text = str(value or "").strip().replace("Z", "+00:00")
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _safe_float(value: Any) -> float | None:
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def load_evidence(manifest_path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    manifest = _read_json(manifest_path)
    if manifest.get("schema") != EVIDENCE_SCHEMA:
        raise ValueError("unsupported family meta-label evidence schema")
    if manifest.get("authority") != "RESEARCH_ONLY_NO_EXECUTION_AUTHORITY":
        raise ValueError("evidence does not declare research-only authority")
    safety = manifest.get("safety") if isinstance(manifest.get("safety"), dict) else {}
    if safety.get("broker_credentials_included") is not False or safety.get("account_state_included") is not False:
        raise ValueError("evidence safety declaration is incomplete")
    data_path = manifest_path.parent / str(manifest.get("data_file") or "")
    if not data_path.is_file() or _sha256(data_path) != manifest.get("data_sha256"):
        raise ValueError("evidence data file hash mismatch")
    rows: list[dict[str, Any]] = []
    seen: dict[str, str] = {}
    with gzip.open(data_path, "rt", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            row = json.loads(line)
            candidate_id = str(row.get("candidate_id") or "")
            if not candidate_id:
                raise ValueError(f"missing candidate_id at line {line_number}")
            fingerprint = hashlib.sha256(
                json.dumps(row, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest()
            previous = seen.get(candidate_id)
            if previous and previous != fingerprint:
                raise ValueError(f"conflicting immutable candidate_id: {candidate_id}")
            if not previous:
                seen[candidate_id] = fingerprint
                rows.append(row)
    expected = int((manifest.get("population") or {}).get("row_count") or -1)
    if expected != len(rows):
        raise ValueError(f"manifest row count mismatch: expected {expected}, got {len(rows)}")
    return manifest, rows


def canonical_shortest_horizon(rows: Iterable[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    selected: dict[tuple[str, ...], dict[str, Any]] = {}
    input_count = 0
    for row in rows:
        input_count += 1
        key = tuple(
            str(row.get(field) or "")
            for field in ("family", "candidate_type", "base_tf", "direction", "decision_time_utc")
        )
        current = selected.get(key)
        rank = (int(row.get("horizon_bars") or 0), str(row.get("candidate_id") or ""))
        if current is None or rank < (
            int(current.get("horizon_bars") or 0), str(current.get("candidate_id") or "")
        ):
            selected[key] = row
    result = sorted(selected.values(), key=lambda item: (str(item.get("decision_time_utc")), str(item.get("candidate_id"))))
    return result, {"input_rows": input_count, "canonical_rows": len(result), "alternate_horizon_rows_excluded": input_count - len(result)}


def independent_rows(rows: Iterable[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    streams: dict[tuple[str, ...], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        stream = tuple(str(row.get(field) or "") for field in ("family", "candidate_type", "base_tf", "direction", "horizon_bars"))
        streams[stream].append(row)
    accepted: list[dict[str, Any]] = []
    excluded = 0
    for stream_rows in streams.values():
        blocked_until: datetime | None = None
        for row in sorted(stream_rows, key=lambda item: (str(item.get("decision_time_utc")), str(item.get("candidate_id")))):
            observed = _parse_time(row.get("decision_time_utc"))
            if blocked_until is not None and observed < blocked_until:
                excluded += 1
                continue
            minutes = TIMEFRAME_MINUTES.get(str(row.get("base_tf") or "").upper())
            if not minutes:
                raise ValueError(f"unsupported base timeframe: {row.get('base_tf')}")
            accepted.append(row)
            blocked_until = observed + timedelta(minutes=minutes * int(row.get("horizon_bars") or 1))
    accepted.sort(key=lambda item: (str(item.get("decision_time_utc")), str(item.get("candidate_id"))))
    return accepted, {"setup_stream_count": len(streams), "independent_rows": len(accepted), "overlap_rows_excluded": excluded}


def chronological_split(rows: list[dict[str, Any]], *, train_fraction: float, validation_fraction: float, minimum_family_rows: int) -> tuple[dict[str, list[dict[str, Any]]], dict[str, Any]]:
    by_family: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_family[str(row.get("family") or "UNKNOWN")].append(row)
    splits = {"train": [], "validation": [], "confirmation": []}
    excluded: dict[str, int] = {}
    family_counts: dict[str, dict[str, int]] = {}
    for family, family_rows in sorted(by_family.items()):
        ordered = sorted(family_rows, key=lambda item: (str(item.get("decision_time_utc")), str(item.get("candidate_id"))))
        if len(ordered) < minimum_family_rows:
            excluded[family] = len(ordered)
            continue
        timestamps = sorted({str(row.get("decision_time_utc")) for row in ordered})
        train_at = max(1, min(len(timestamps) - 2, int(len(timestamps) * train_fraction)))
        validation_at = max(train_at + 1, min(len(timestamps) - 1, int(len(timestamps) * (train_fraction + validation_fraction))))
        train_cut = timestamps[train_at]
        validation_cut = timestamps[validation_at]
        counts = {"train": 0, "validation": 0, "confirmation": 0}
        for row in ordered:
            timestamp = str(row.get("decision_time_utc"))
            bucket = "train" if timestamp < train_cut else "validation" if timestamp < validation_cut else "confirmation"
            splits[bucket].append(row)
            counts[bucket] += 1
        family_counts[family] = counts
    return splits, {"included_family_count": len(family_counts), "excluded_small_families": excluded, "family_split_counts": family_counts}


def _bucket(value: Any, cuts: tuple[float, ...]) -> str:
    number = _safe_float(value)
    if number is None:
        return "UNKNOWN"
    for cut in cuts:
        if number <= cut:
            return f"LE_{cut:g}"
    return f"GT_{cuts[-1]:g}"


def feature_tokens(row: dict[str, Any], mode: str) -> list[str]:
    family = str(row.get("family") or "UNKNOWN")
    candidate = str(row.get("candidate_type") or "UNKNOWN")
    direction = str(row.get("direction") or "UNKNOWN")
    base_tf = str(row.get("base_tf") or "UNKNOWN")
    horizon = str(row.get("horizon_bars") or "UNKNOWN")
    family_tokens = [
        f"family={family}", f"setup={family}|{candidate}",
        f"family_direction={family}|{direction}", f"tf_horizon={base_tf}|{horizon}",
    ]
    observed = _parse_time(row.get("decision_time_utc"))
    categorical = (
        "direction", "base_tf", "session_bucket", "atr_bucket", "alignment",
        "prior_day_relation", "prior_week_relation", "nearest_level",
        "directional_level_setup", "base_trend_bias", "daily_trend_bias",
        "htf_trend_bias", "macro_status", "macro_blackout", "stop_model",
    )
    context_tokens = [f"{field}={row.get(field) if row.get(field) not in (None, '') else 'UNKNOWN'}" for field in categorical]
    context_tokens.extend(
        [
            f"utc_hour_block={observed.hour // 3}",
            f"weekday={observed.weekday()}",
            f"month={observed.month}",
            f"atr_pips={_bucket(row.get('base_atr14_pips'), (3, 5, 8, 12, 20))}",
            f"ema20_distance={_bucket(abs(_safe_float(row.get('base_distance_to_ema20_pips')) or 0.0), (2, 5, 10, 20, 40))}",
            f"slope_abs={_bucket(abs(_safe_float(row.get('base_slope10_pips')) or 0.0), (1, 2, 4, 8, 16))}",
            f"nearest_distance={_bucket(row.get('nearest_level_distance_pips'), (1, 3, 5, 10, 20))}",
            f"stop_pips={_bucket(row.get('stop_pips'), (5, 8, 12, 15, 25))}",
            f"target_r={_bucket(row.get('target_r'), (0.75, 1, 1.5, 2, 3))}",
        ]
    )
    if mode == "family":
        return family_tokens
    if mode == "context":
        return context_tokens
    if mode == "combined":
        return family_tokens + context_tokens
    raise ValueError(f"unsupported feature mode: {mode}")


def _sigmoid(value: float) -> float:
    if value >= 0:
        return 1.0 / (1.0 + math.exp(-min(value, 35.0)))
    exp_value = math.exp(max(value, -35.0))
    return exp_value / (1.0 + exp_value)


def fit_logistic(rows: list[dict[str, Any]], *, mode: str, epochs: int, learning_rate: float, l2: float, seed: int) -> dict[str, Any]:
    vocabulary: dict[str, int] = {}
    encoded: list[tuple[list[int], float]] = []
    for row in rows:
        ids = []
        for token in feature_tokens(row, mode):
            ids.append(vocabulary.setdefault(token, len(vocabulary)))
        encoded.append((ids, 1.0 if float(row["net_r_close"]) > 0 else 0.0))
    weights = [0.0] * len(vocabulary)
    positive_rate = sum(label for _, label in encoded) / max(1, len(encoded))
    intercept = math.log(max(1e-6, positive_rate) / max(1e-6, 1.0 - positive_rate))
    rng = random.Random(seed)
    order = list(range(len(encoded)))
    for epoch in range(max(1, epochs)):
        rng.shuffle(order)
        rate = learning_rate / math.sqrt(epoch + 1.0)
        for index in order:
            ids, label = encoded[index]
            score = intercept + sum(weights[token_id] for token_id in ids)
            error = label - _sigmoid(score)
            intercept += rate * error
            for token_id in ids:
                weights[token_id] += rate * (error - l2 * weights[token_id])
    return {"mode": mode, "vocabulary": vocabulary, "weights": weights, "intercept": intercept}


def predict(model: dict[str, Any], row: dict[str, Any]) -> float:
    vocabulary = model["vocabulary"]
    score = float(model["intercept"])
    for token in feature_tokens(row, str(model["mode"])):
        token_id = vocabulary.get(token)
        if token_id is not None:
            score += model["weights"][token_id]
    return _sigmoid(score)


def _auc(labels: list[int], scores: list[float]) -> float | None:
    positives = sum(labels)
    negatives = len(labels) - positives
    if not positives or not negatives:
        return None
    ordered = sorted(zip(scores, labels), key=lambda item: item[0])
    rank_sum = 0.0
    index = 0
    while index < len(ordered):
        end = index + 1
        while end < len(ordered) and ordered[end][0] == ordered[index][0]:
            end += 1
        average_rank = (index + 1 + end) / 2.0
        rank_sum += average_rank * sum(label for _, label in ordered[index:end])
        index = end
    return (rank_sum - positives * (positives + 1) / 2.0) / (positives * negatives)


def model_metrics(model: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
    labels = [1 if float(row["net_r_close"]) > 0 else 0 for row in rows]
    scores = [predict(model, row) for row in rows]
    brier = sum((score - label) ** 2 for score, label in zip(scores, labels)) / max(1, len(rows))
    log_loss = -sum(label * math.log(max(score, 1e-9)) + (1 - label) * math.log(max(1 - score, 1e-9)) for score, label in zip(scores, labels)) / max(1, len(rows))
    ranked = sorted(zip(scores, rows), key=lambda item: item[0], reverse=True)
    top = [row for _, row in ranked[: max(1, len(ranked) // 5)]]
    all_net = [float(row["net_r_close"]) for row in rows]
    top_net = [float(row["net_r_close"]) for row in top]
    return {
        "count": len(rows), "positive_rate": round(sum(labels) / max(1, len(labels)), 6),
        "auc": round(_auc(labels, scores), 6) if _auc(labels, scores) is not None else None,
        "brier": round(brier, 6), "log_loss": round(log_loss, 6),
        "average_net_r": round(sum(all_net) / max(1, len(all_net)), 6),
        "top_quintile_count": len(top),
        "top_quintile_positive_rate": round(sum(1 for row in top if float(row["net_r_close"]) > 0) / max(1, len(top)), 6),
        "top_quintile_average_net_r": round(sum(top_net) / max(1, len(top_net)), 6),
    }


def _bh(rows: list[dict[str, Any]]) -> None:
    ordered = sorted(enumerate(rows), key=lambda item: float(item[1]["p_value"]))
    running = 1.0
    for reverse_index in range(len(ordered) - 1, -1, -1):
        original, row = ordered[reverse_index]
        rank = reverse_index + 1
        running = min(running, float(row["p_value"]) * len(rows) / rank)
        rows[original]["q_value_bh"] = round(running, 8)


def context_diagnostics(validation: list[dict[str, Any]], *, minimum_count: int) -> dict[str, Any]:
    family_labels: dict[str, list[float]] = defaultdict(list)
    family_net: dict[str, list[float]] = defaultdict(list)
    for row in validation:
        family = str(row.get("family"))
        family_labels[family].append(1.0 if float(row["net_r_close"]) > 0 else 0.0)
        family_net[family].append(float(row["net_r_close"]))
    family_positive_rate = {
        key: sum(values) / len(values) for key, values in family_labels.items()
    }
    family_mean_net = {key: sum(values) / len(values) for key, values in family_net.items()}
    buckets: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for row in validation:
        label = 1.0 if float(row["net_r_close"]) > 0 else 0.0
        family = str(row.get("family"))
        probability_residual = label - family_positive_rate[family]
        net_residual = float(row["net_r_close"]) - family_mean_net[family]
        for token in feature_tokens(row, "context"):
            buckets[token].append((probability_residual, net_residual))
    tests = []
    for token, values in buckets.items():
        if len(values) < minimum_count:
            continue
        probability_values = [value[0] for value in values]
        net_values = [value[1] for value in values]
        mean_probability = sum(probability_values) / len(values)
        variance = sum((value - mean_probability) ** 2 for value in probability_values) / max(1, len(values) - 1)
        standard_error = math.sqrt(variance / len(values)) if variance > 0 else 0.0
        z_score = mean_probability / standard_error if standard_error > 0 else 0.0
        p_value = math.erfc(abs(z_score) / math.sqrt(2.0)) if standard_error > 0 else 1.0
        tests.append({
            "context_token": token, "count": len(values),
            "positive_probability_residual": round(mean_probability, 6),
            "family_adjusted_average_net_r": round(sum(net_values) / len(values), 6),
            "p_value": round(p_value, 8),
        })
    _bh(tests)
    positive = sorted((row for row in tests if row["positive_probability_residual"] > 0), key=lambda row: (row["q_value_bh"], -row["family_adjusted_average_net_r"]))
    negative = sorted((row for row in tests if row["positive_probability_residual"] < 0), key=lambda row: (row["q_value_bh"], row["family_adjusted_average_net_r"]))
    return {
        "tested_context_count": len(tests), "minimum_context_count": minimum_count,
        "fdr_method": "BENJAMINI_HOCHBERG", "fdr_threshold": 0.05,
        "significant_positive_count": sum(1 for row in positive if row["q_value_bh"] <= 0.05),
        "significant_negative_count": sum(1 for row in negative if row["q_value_bh"] <= 0.05),
        "top_positive_contexts": positive[:25], "top_negative_contexts": negative[:25],
    }


def run_study(manifest_path: Path, contract_path: Path) -> dict[str, Any]:
    contract = _read_json(contract_path)
    if contract.get("schema") != "UNIVERSAL_FAMILY_META_LABEL_CONTRACT_V1":
        raise ValueError("unsupported family meta-label contract schema")
    manifest, raw_rows = load_evidence(manifest_path)
    canonical, canonical_audit = canonical_shortest_horizon(raw_rows)
    independent, independence_audit = independent_rows(canonical)
    split = contract["chronological_split"]
    splits, split_audit = chronological_split(
        independent,
        train_fraction=float(split["train_fraction"]),
        validation_fraction=float(split["validation_fraction"]),
        minimum_family_rows=int(split["minimum_independent_rows_per_family"]),
    )
    training = contract["training"]
    models = {
        mode: fit_logistic(
            splits["train"], mode=mode, epochs=int(training["epochs"]),
            learning_rate=float(training["learning_rate"]), l2=float(training["l2"]),
            seed=int(training["seed"]),
        )
        for mode in ("family", "context", "combined")
    }
    metrics = {mode: model_metrics(model, splits["validation"]) for mode, model in models.items()}
    baseline = metrics["family"]
    combined = metrics["combined"]
    deltas = {
        "auc_vs_family": round((combined["auc"] or 0.0) - (baseline["auc"] or 0.0), 6),
        "brier_improvement_vs_family": round(baseline["brier"] - combined["brier"], 6),
        "top_quintile_net_r_lift_vs_family": round(combined["top_quintile_average_net_r"] - baseline["top_quintile_average_net_r"], 6),
    }
    gates = contract["development_gates"]
    gate_checks = {
        "minimum_validation_rows": len(splits["validation"]) >= int(gates["minimum_validation_rows"]),
        "minimum_auc_lift": deltas["auc_vs_family"] >= float(gates["minimum_auc_lift_vs_family"]),
        "minimum_brier_improvement": deltas["brier_improvement_vs_family"] >= float(gates["minimum_brier_improvement_vs_family"]),
        "minimum_top_quintile_net_r_lift": deltas["top_quintile_net_r_lift_vs_family"] >= float(gates["minimum_top_quintile_net_r_lift_vs_family"]),
    }
    confirmation_ids = sorted(str(row.get("candidate_id")) for row in splits["confirmation"])
    confirmation_hash = hashlib.sha256("\n".join(confirmation_ids).encode("utf-8")).hexdigest()
    diagnostics = context_diagnostics(
        splits["validation"],
        minimum_count=int(contract["diagnostics"]["minimum_context_count"]),
    )
    all_pass = all(gate_checks.values())
    return {
        "schema": SCHEMA, "study_id": contract["study_id"],
        "status": "DEVELOPMENT_SURVIVOR_AWAITING_CONFIRMATION" if all_pass else "DEVELOPMENT_REJECTED",
        "reason": "ALL_PREDECLARED_DEVELOPMENT_GATES_PASSED" if all_pass else "ONE_OR_MORE_PREDECLARED_DEVELOPMENT_GATES_FAILED",
        "source_manifest_id": manifest["manifest_id"], "source_commit": manifest["source_commit"],
        "population": {"raw_rows": len(raw_rows), **canonical_audit, **independence_audit, **split_audit,
                       "train_rows": len(splits["train"]), "validation_rows": len(splits["validation"]),
                       "sealed_confirmation_rows": len(splits["confirmation"])},
        "methodology": {
            "canonical_outcome": "SHORTEST_AVAILABLE_HORIZON_PER_FAMILY_SETUP_EVENT",
            "positive_label": "NET_R_CLOSE_GT_ZERO",
            "non_overlapping_holds": True,
            "family_chronological_split": True,
            "confirmation_outcomes_evaluated": False,
            "confirmation_id_sha256": confirmation_hash,
            "models": ["FAMILY_BASELINE", "CONTEXT_ONLY", "FAMILY_PLUS_CONTEXT"],
        },
        "validation_metrics": metrics, "incremental_deltas": deltas,
        "development_gate_checks": gate_checks, "context_diagnostics": diagnostics,
        "authority": {
            "research_only": True, "finding_activates_strategy": False,
            "selector_written": False, "lifecycle_written": False,
            "paper_or_live_permission_changed": False, "order_paths_loaded": False,
        },
    }

