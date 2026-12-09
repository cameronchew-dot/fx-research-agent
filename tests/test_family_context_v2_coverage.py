import gzip
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from fx_research_agent.family_context_v2_coverage import build_coverage_report


class FamilyContextV2CoverageTest(unittest.TestCase):
    def test_coverage_is_outcome_blind_and_hmm_stays_excluded(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rows = []
            for index in range(40):
                rows.append({
                    "candidate_id": f"c{index}", "family": f"F{index % 2}",
                    "candidate_type": "T", "base_tf": "M15", "direction": "LONG",
                    "decision_time_utc": f"2026-01-{1 + index // 4:02d}T{(index % 4) * 4:02d}:00:00Z",
                    "horizon_bars": 4, "net_r_close": 1.0,
                })
            data = root / "rows.jsonl.gz"
            with gzip.open(data, "wt") as handle:
                for row in rows:
                    handle.write(json.dumps(row) + "\n")
            evidence = root / "manifest.json"
            evidence.write_text(json.dumps({
                "schema": "EUR_FAMILY_META_LABEL_EVIDENCE_V1",
                "manifest_id": "m1", "source_commit": "abc",
                "authority": "RESEARCH_ONLY_NO_EXECUTION_AUTHORITY",
                "data_file": data.name, "data_sha256": hashlib.sha256(data.read_bytes()).hexdigest(),
                "population": {"row_count": len(rows)},
                "safety": {"broker_credentials_included": False, "account_state_included": False},
            }))
            context = root / "context.json"
            context.write_text(json.dumps({
                "schema": "EUR_FAMILY_CONTEXT_V2_COVERAGE_EXPORT_V1",
                "authority": "OUTCOME_BLIND_CONTEXT_COVERAGE_ONLY", "source_commit": "def",
                "sources": {
                    "markov_m15": {"first_utc": "2025-12-01T00:00:00Z", "last_utc": "2026-12-01T00:00:00Z", "rolling_warmup_bars": 32},
                    "hmm_m15": {"eligible_for_retrospective_v2": False, "reason": "NON_CAUSAL"},
                    "garch": {},
                    "quote_pressure": {"first_utc": "2025-12-01T00:00:00Z", "last_utc": "2026-12-01T00:00:00Z"},
                },
                "safety": {"outcomes_included": False, "account_state_included": False},
            }))
            payload = root / "cme.payload.json"
            payload.write_text("{}")
            cme = root / "cme.manifest.json"
            cme.write_text(json.dumps({
                "schema": "FX_MARKET_DATA_EXPORT_V1", "instrument": "6E",
                "manifest_id": "cme", "payload_path": payload.name,
                "payload_sha256": hashlib.sha256(payload.read_bytes()).hexdigest(),
                "window_start_utc": "2025-01-01T00:00:00Z", "window_end_utc": "2027-01-01T00:00:00Z",
                "provider_provenance": {"derivation_algorithm": "CME_FX_CAUSAL_CONTINUOUS_V1"},
            }))
            contract = root / "contract.json"
            contract.write_text(json.dumps({
                "schema": "UNIVERSAL_FAMILY_CONTEXT_V2_COVERAGE_CONTRACT_V1", "study_id": "test",
                "cohort_gates": {
                    key: {"minimum_independent_events": 1, "minimum_families": 1}
                    for key in ("MARKOV_M15_PLUS_CME_6E", "GARCH_HTF_PLUS_CME_6E", "QUOTE_MARKOV_CME_FORWARD_OVERLAP")
                },
            }))
            report = build_coverage_report(evidence, context, cme, contract)
            self.assertFalse(report["source_coverage"]["hmm_m15"]["eligible_for_retrospective_v2"])
            self.assertFalse(report["authority"]["outcome_metrics_computed"])
            self.assertIn("MARKOV_M15_PLUS_CME_6E", report["eligible_cohorts"])


if __name__ == "__main__":
    unittest.main()
