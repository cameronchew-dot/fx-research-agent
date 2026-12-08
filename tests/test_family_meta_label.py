import gzip
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from fx_research_agent.family_meta_label import (
    canonical_shortest_horizon,
    chronological_split,
    context_diagnostics,
    independent_rows,
    load_evidence,
)


class FamilyMetaLabelTest(unittest.TestCase):
    def test_canonical_horizon_and_non_overlap(self):
        rows = [
            {"candidate_id": "a8", "family": "F", "candidate_type": "T", "base_tf": "M15", "direction": "LONG", "decision_time_utc": "2026-01-01T00:00:00Z", "horizon_bars": 8},
            {"candidate_id": "a4", "family": "F", "candidate_type": "T", "base_tf": "M15", "direction": "LONG", "decision_time_utc": "2026-01-01T00:00:00Z", "horizon_bars": 4},
            {"candidate_id": "b4", "family": "F", "candidate_type": "T", "base_tf": "M15", "direction": "LONG", "decision_time_utc": "2026-01-01T00:30:00Z", "horizon_bars": 4},
            {"candidate_id": "c4", "family": "F", "candidate_type": "T", "base_tf": "M15", "direction": "LONG", "decision_time_utc": "2026-01-01T01:00:00Z", "horizon_bars": 4},
        ]
        canonical, audit = canonical_shortest_horizon(rows)
        self.assertEqual(audit["alternate_horizon_rows_excluded"], 1)
        self.assertEqual(canonical[0]["candidate_id"], "a4")
        independent, overlap = independent_rows(canonical)
        self.assertEqual([row["candidate_id"] for row in independent], ["a4", "c4"])
        self.assertEqual(overlap["overlap_rows_excluded"], 1)

    def test_family_split_keeps_final_slice_sealed(self):
        rows = []
        for index in range(40):
            rows.append({"candidate_id": f"c{index}", "family": "F", "decision_time_utc": f"2026-01-{index + 1:02d}T00:00:00Z"})
        splits, audit = chronological_split(rows, train_fraction=0.6, validation_fraction=0.2, minimum_family_rows=30)
        self.assertTrue(splits["train"] and splits["validation"] and splits["confirmation"])
        self.assertLess(max(row["decision_time_utc"] for row in splits["validation"]), min(row["decision_time_utc"] for row in splits["confirmation"]))
        self.assertEqual(audit["included_family_count"], 1)

    def test_manifest_hash_and_conflicting_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / "rows.jsonl.gz"
            rows = [
                {"candidate_id": "same", "x": 1},
                {"candidate_id": "same", "x": 2},
            ]
            with gzip.open(data, "wt", encoding="utf-8") as handle:
                for row in rows:
                    handle.write(json.dumps(row) + "\n")
            digest = hashlib.sha256(data.read_bytes()).hexdigest()
            manifest = {
                "schema": "EUR_FAMILY_META_LABEL_EVIDENCE_V1",
                "authority": "RESEARCH_ONLY_NO_EXECUTION_AUTHORITY",
                "data_file": data.name, "data_sha256": digest,
                "population": {"row_count": 2},
                "safety": {"broker_credentials_included": False, "account_state_included": False},
            }
            manifest_path = root / "manifest.json"
            manifest_path.write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, "conflicting immutable candidate_id"):
                load_evidence(manifest_path)

    def test_context_diagnostics_remove_family_mix(self):
        rows = []
        for family, session, winners in (("A", "ASIA", 8), ("B", "NY", 2)):
            for index in range(10):
                rows.append({
                    "family": family, "candidate_id": f"{family}{index}",
                    "decision_time_utc": f"2026-01-{index + 1:02d}T00:00:00Z",
                    "net_r_close": 1.0 if index < winners else -1.0,
                    "session_bucket": session,
                })
        report = context_diagnostics(rows, minimum_count=5)
        surfaced = {
            row["context_token"]
            for row in report["top_positive_contexts"] + report["top_negative_contexts"]
        }
        self.assertNotIn("session_bucket=ASIA", surfaced)
        self.assertNotIn("session_bucket=NY", surfaced)
        self.assertEqual(report["significant_positive_count"], 0)
        self.assertEqual(report["significant_negative_count"], 0)


if __name__ == "__main__":
    unittest.main()
