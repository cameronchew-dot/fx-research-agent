from __future__ import annotations

import hashlib
import json
from datetime import timedelta
from pathlib import Path
from typing import Any

from fx_research_agent.family_meta_label import (
    canonical_shortest_horizon,
    independent_rows,
    load_evidence,
    _parse_time,
)


SCHEMA = "UNIVERSAL_FAMILY_CONTEXT_V2_COVERAGE_REPORT_V1"


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected JSON object: {path}")
    return value


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_context_coverage(path: Path) -> dict[str, Any]:
    payload = read_json(path)
    if payload.get("schema") != "EUR_FAMILY_CONTEXT_V2_COVERAGE_EXPORT_V1":
        raise ValueError("unsupported context coverage export")
    if payload.get("authority") != "OUTCOME_BLIND_CONTEXT_COVERAGE_ONLY":
        raise ValueError("context coverage export is not outcome-blind")
    safety = payload.get("safety") or {}
    if safety.get("outcomes_included") is not False or safety.get("account_state_included") is not False:
        raise ValueError("unsafe context coverage export")
    return payload


def validate_cme_manifest(path: Path) -> dict[str, Any]:
    manifest = read_json(path)
    if manifest.get("schema") != "FX_MARKET_DATA_EXPORT_V1":
        raise ValueError("unsupported CME manifest schema")
    if manifest.get("instrument") != "6E":
        raise ValueError("CME manifest is not 6E")
    provenance = manifest.get("provider_provenance") or {}
    if provenance.get("derivation_algorithm") != "CME_FX_CAUSAL_CONTINUOUS_V1":
        raise ValueError("CME source is not the causal continuous series")
    payload_path = path.parent / str(manifest.get("payload_path") or "")
    if not payload_path.is_file() or sha256(payload_path) != manifest.get("payload_sha256"):
        raise ValueError("CME manifest payload hash mismatch")
    return manifest


def _in_range(row: dict[str, Any], first: str | None, last: str | None) -> bool:
    if not first or not last:
        return False
    observed = _parse_time(row.get("decision_time_utc"))
    return _parse_time(first) <= observed <= _parse_time(last)


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "independent_event_count": len(rows),
        "family_count": len({str(row.get("family")) for row in rows}),
        "first_decision_time_utc": min((str(row.get("decision_time_utc")) for row in rows), default=None),
        "last_decision_time_utc": max((str(row.get("decision_time_utc")) for row in rows), default=None),
    }


def build_coverage_report(
    evidence_manifest_path: Path,
    context_coverage_path: Path,
    cme_manifest_path: Path,
    contract_path: Path,
) -> dict[str, Any]:
    evidence_manifest, raw = load_evidence(evidence_manifest_path)
    context = validate_context_coverage(context_coverage_path)
    cme = validate_cme_manifest(cme_manifest_path)
    contract = read_json(contract_path)
    if contract.get("schema") != "UNIVERSAL_FAMILY_CONTEXT_V2_COVERAGE_CONTRACT_V1":
        raise ValueError("unsupported V2 coverage contract")
    canonical, canonical_audit = canonical_shortest_horizon(raw)
    events, independence_audit = independent_rows(canonical)
    sources = context["sources"]
    markov = sources["markov_m15"]
    markov_first = _parse_time(markov["first_utc"]) + timedelta(minutes=15 * int(markov["rolling_warmup_bars"]))
    markov_first_text = markov_first.isoformat().replace("+00:00", "Z")
    markov_rows = [
        row for row in events
        if str(row.get("base_tf")).upper() == "M15"
        and _in_range(row, markov_first_text, markov.get("last_utc"))
    ]
    garch_rows = []
    for row in events:
        timeframe = str(row.get("base_tf") or "").upper()
        source = (sources.get("garch") or {}).get(timeframe)
        if source and source.get("past_only_walk_forward") and _in_range(row, source.get("first_utc"), source.get("last_utc")):
            garch_rows.append(row)
    quote = sources["quote_pressure"]
    quote_rows = [row for row in events if _in_range(row, quote.get("first_utc"), quote.get("last_utc"))]
    cme_rows = [row for row in events if _in_range(row, cme.get("window_start_utc"), cme.get("window_end_utc"))]
    cme_ids = {str(row.get("candidate_id")) for row in cme_rows}
    markov_cme = [row for row in markov_rows if str(row.get("candidate_id")) in cme_ids]
    garch_cme = [row for row in garch_rows if str(row.get("candidate_id")) in cme_ids]
    quote_ids = {str(row.get("candidate_id")) for row in quote_rows}
    quote_markov_cme = [row for row in markov_cme if str(row.get("candidate_id")) in quote_ids]
    cohorts = {
        "MARKOV_M15_PLUS_CME_6E": summarize(markov_cme),
        "GARCH_HTF_PLUS_CME_6E": summarize(garch_cme),
        "QUOTE_MARKOV_CME_FORWARD_OVERLAP": summarize(quote_markov_cme),
    }
    thresholds = contract["cohort_gates"]
    for cohort_id, summary in cohorts.items():
        gate = thresholds[cohort_id]
        summary["minimum_event_gate"] = int(gate["minimum_independent_events"])
        summary["minimum_family_gate"] = int(gate["minimum_families"])
        summary["coverage_gate_pass"] = (
            summary["independent_event_count"] >= int(gate["minimum_independent_events"])
            and summary["family_count"] >= int(gate["minimum_families"])
        )
    eligible = [key for key, value in cohorts.items() if value["coverage_gate_pass"]]
    return {
        "schema": SCHEMA,
        "study_id": contract["study_id"],
        "status": "READY_FOR_COHORT_PREDECLARATION" if eligible else "BLOCKED_INSUFFICIENT_CONTEXT_COVERAGE",
        "source_evidence_manifest_id": evidence_manifest["manifest_id"],
        "source_context_commit": context["source_commit"],
        "source_cme_manifest_id": cme["manifest_id"],
        "population": {"raw_rows": len(raw), **canonical_audit, **independence_audit},
        "source_coverage": {
            "markov_m15": summarize(markov_rows),
            "garch_htf": summarize(garch_rows),
            "quote_pressure": summarize(quote_rows),
            "cme_6e": summarize(cme_rows),
            "hmm_m15": sources["hmm_m15"],
        },
        "cohorts": cohorts,
        "eligible_cohorts": eligible,
        "authority": {
            "outcome_metrics_computed": False,
            "confirmation_opened": False,
            "may_activate_strategy": False,
            "may_change_lifecycle_or_execution": False,
        },
    }

