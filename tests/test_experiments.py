import gzip
import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from fx_research_agent.campaigns import approve_campaign, register_campaign
from fx_research_agent.campaign_reviews import review_campaign
from fx_research_agent.evidence import register_manifest
from fx_research_agent.experiments import (
    _hmm_direction_alignment,
    _quote_pressure_eligible_rows,
    _source_reports,
    _strategy_shadow_eligible_rows,
    run_campaign,
)
from fx_research_agent.storage import initialize, payload_hash
from tests.test_campaigns import campaign_payload


class ExperimentTests(unittest.TestCase):
    def test_hmm_direction_alignment_is_past_packet_relative_to_route(self):
        self.assertEqual(
            _hmm_direction_alignment(
                {
                    "direction": "LONG",
                    "feature_packet": {"hmm_state": "HMM_UP_EXPANDING_HIGHVOL"},
                }
            ),
            "ALIGNED",
        )
        self.assertEqual(
            _hmm_direction_alignment(
                {
                    "direction": "SHORT",
                    "feature_packet": {"hmm_state": "HMM_UP_EXPANDING_HIGHVOL"},
                }
            ),
            "OPPOSED",
        )
        self.assertIsNone(
            _hmm_direction_alignment(
                {
                    "direction": "LONG",
                    "feature_packet": {"hmm_state": "HMM_FLAT_NORMAL_NORMALVOL"},
                }
            )
        )

    def test_hmm_direction_campaign_separates_aligned_and_opposed_routes(self):
        campaign = campaign_payload()
        campaign["instrument"] = "EUR_USD"
        campaign["population"] = {
            "source": "EUR_AGENT_STRATEGY_SHADOW_FORWARD_ONLY",
            "mechanism_id": "LONDON_ORB_REVERSAL_CONFIRMATION",
            "setup_id": "LONDON_ORB_SWEEP_CLOSE_INSIDE_REVERSAL_V3",
            "comparator_setup_id": "LONDON_ORB_SWEEP_CLOSE_INSIDE_BREAKOUT_CONTROL_V3",
            "timeframe": "M15",
            "outcome_horizon_m15_bars": 16,
            "entry_model": "NEXT_M15_OPEN_WITH_DECISION_SPREAD",
            "same_bar_tie_policy": "STOP_FIRST_CONSERVATIVE",
        }
        campaign["exact_specification"]["cohort_rule"] = {
            "type": "HMM_DIRECTION_ALIGNMENT",
            "treatment_alignment": "ALIGNED",
            "comparator_alignment": "OPPOSED",
        }
        events = {}
        outcomes = {}
        for suffix, direction, state in (
            ("ALIGNED", "LONG", "HMM_UP_EXPANDING_HIGHVOL"),
            ("OPPOSED", "SHORT", "HMM_UP_EXPANDING_HIGHVOL"),
            ("FLAT", "LONG", "HMM_FLAT_NORMAL_NORMALVOL"),
        ):
            event_id = f"EVENT_{suffix}"
            events[event_id] = {
                "event_id": event_id,
                "mechanism_id": "LONDON_ORB_REVERSAL_CONFIRMATION",
                "setup_id": "LONDON_ORB_SWEEP_CLOSE_INSIDE_REVERSAL_V3",
                "instrument": "EUR_USD",
                "direction": direction,
                "decision_time_utc": "2026-11-26T08:00:00Z",
                "base_timeframe": "M15",
                "feature_packet": {"hmm_state": state},
            }
            outcomes[event_id] = {
                "outcome_id": f"OUTCOME_{suffix}",
                "event_id": event_id,
                "observed_at_utc": "2026-11-26T12:00:00Z",
                "realized_net_r": 1.0,
                "entry_model": "NEXT_M15_OPEN_WITH_DECISION_SPREAD",
                "horizon_bars": 16,
                "same_bar_tie_policy": "STOP_FIRST_CONSERVATIVE",
            }
        rows = _strategy_shadow_eligible_rows(
            {"strategy_events": events, "strategy_outcomes": outcomes},
            campaign,
            "2026-11-25T17:40:00Z",
            "2026-11-26T13:00:00Z",
        )

        self.assertEqual(
            {(row["candidate_id"], row["cohort"]) for row in rows},
            {
                ("EVENT_ALIGNED", "TREATMENT"),
                ("EVENT_OPPOSED", "COMPARATOR"),
            },
        )

    def setUp(self):
        self.connection = sqlite3.connect(":memory:")
        self.connection.row_factory = sqlite3.Row
        initialize(self.connection)
        self.connection.execute(
            "INSERT INTO hypotheses VALUES (?,?,?,?,?,?,?)",
            ("HYP_1", "hash", json.dumps({"hypothesis_id": "HYP_1"}), "repo", "commit", "path", "2026-10-13T00:00:00Z"),
        )
        self.connection.commit()

    def tearDown(self):
        self.connection.close()

    def _campaign(self, root: Path) -> tuple[Path, dict]:
        payload = campaign_payload()
        payload["required_data_classes"] = [
            "FORWARD_FAILED_AUCTION_EPISODES",
            "FORWARD_RULE_BASELINE_OUTCOMES",
        ]
        payload["population"] = {
            "source": "FORWARD",
            "allowed_levels": ["PRIOR_DAY_HIGH"],
            "timeframe": "M15",
            "outcome_horizon_m15_bars": 16,
            "entry_model": "NEXT_M15_OPEN_WITH_DECISION_SPREAD",
            "same_bar_tie_policy": "STOP_FIRST_CONSERVATIVE",
        }
        payload["exact_specification"] = {"objective_room": {"minimum_reward_room_r": 2.0}}
        payload["review_gates"] = {
            "minimum_resolved_independent_treatment_episodes": 1,
            "minimum_resolved_independent_comparator_episodes": 1,
        }
        path = root / "campaign.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path, payload

    def _evidence(self, root: Path) -> Path:
        candidates = []
        contexts = []
        outcomes = []
        rows = [
            ("C1", "E1", "2026-10-13T02:00:00Z", "ALIGNED", 2.5, "FORWARD_ABSTENTION_COUNTERFACTUAL", 1.0),
            ("C2", "E2", "2026-10-13T03:00:00Z", "OPPOSED", 2.5, "FORWARD_ABSTENTION_COUNTERFACTUAL", -1.0),
            ("C3", "E2", "2026-10-13T04:00:00Z", "ALIGNED", 3.0, "FORWARD_ABSTENTION_COUNTERFACTUAL", 5.0),
            ("C4", "E3", "2026-10-13T05:00:00Z", "ALIGNED", 3.0, "FORWARD_SHADOW_ACTION", 0.5),
        ]
        for candidate_id, episode_id, decision_time, alignment, room, source, net_r in rows:
            candidates.append(
                {
                    "candidate_id": candidate_id,
                    "episode_id": episode_id,
                    "instrument": "EUR_USD",
                    "mechanism_class": "OBJECTIVE_LEVEL_FAILED_AUCTION",
                    "base_timeframe": "M15",
                    "level_signature": "PRIOR_DAY_HIGH",
                    "decision_time_utc": decision_time,
                }
            )
            contexts.append(
                {
                    "candidate_id": candidate_id,
                    "created_at_utc": decision_time,
                    "as_of_utc": decision_time,
                    "daily_trend": {"status": "READY", "direction_alignment": alignment},
                    "target_room": {"status": "READY", "reward_room_r": room},
                }
            )
            outcomes.append(
                {
                    "outcome_id": f"O_{candidate_id}",
                    "candidate_id": candidate_id,
                    "arm_id": "RULE_BASELINE",
                    "observed_at_utc": "2026-10-13T10:00:00Z",
                    "outcome_source": source,
                    "realized_net_r": net_r,
                    "entry_model": "NEXT_M15_OPEN_WITH_DECISION_SPREAD",
                    "horizon_bars": 16,
                    "same_bar_tie_policy": "STOP_FIRST_CONSERVATIVE",
                }
            )
        payload = {
            "schema": "FX_RESEARCH_EVIDENCE_PAYLOAD_V1",
            "manifest_id": "EVIDENCE_TEST",
            "data_classes": ["FORWARD_FAILED_AUCTION_EPISODES", "FORWARD_RULE_BASELINE_OUTCOMES"],
            "candidate_episode_facts": candidates,
            "trend_location_range_context_facts": contexts,
            "rule_baseline_outcome_facts": outcomes,
        }
        payload_path = root / "EVIDENCE_TEST.payload.json.gz"
        with gzip.open(payload_path, "wt", encoding="utf-8") as handle:
            json.dump(payload, handle)
        manifest = {
            "manifest_id": "EVIDENCE_TEST",
            "schema": "FX_RESEARCH_EVIDENCE_EXPORT_V1",
            "created_at_utc": "2026-10-13T10:00:00Z",
            "source_system": "EUR_AGENT_FORWARD_EVIDENCE",
            "instrument": "EUR_USD",
            "window_start_utc": "2026-10-13T02:00:00Z",
            "window_end_utc": "2026-10-13T10:00:00Z",
            "payload_sha256": hashlib.sha256(payload_path.read_bytes()).hexdigest(),
            "payload_path": payload_path.name,
            "freshness_status": "FRESH",
            "gap_status": "COMPLETE",
            "data_classes": payload["data_classes"],
        }
        manifest_path = root / "EVIDENCE_TEST.manifest.json"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        register_manifest(self.connection, manifest_path)
        return manifest_path

    def test_draft_campaign_cannot_run(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            register_campaign(self.connection, self._campaign(root)[0])
            self._evidence(root)
            with self.assertRaisesRegex(ValueError, "explicit human approval"):
                run_campaign(self.connection, "CAMPAIGN_1", root)

    def test_approved_run_is_forward_only_episode_deduplicated_and_source_separated(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            registered = register_campaign(self.connection, self._campaign(root)[0])
            approve_campaign(
                self.connection,
                "CAMPAIGN_1",
                expected_payload_hash=registered["campaign_payload_hash"],
                approved_by="CAMERON",
                reason="Exact specification reviewed",
                approved_at_utc="2026-10-13T01:00:00Z",
            )
            self._evidence(root)
            first = run_campaign(self.connection, "CAMPAIGN_1", root, evaluated_at_utc="2026-10-13T11:00:00Z")
            second = run_campaign(self.connection, "CAMPAIGN_1", root, evaluated_at_utc="2026-10-13T12:00:00Z")

        self.assertTrue(first["inserted"])
        self.assertFalse(second["inserted"])
        self.assertEqual(
            first["evaluation_logic_version"],
            "FX_RESEARCH_EXPERIMENT_EVALUATION_LOGIC_V4",
        )
        self.assertEqual(first["independent_episode_count"], 3)
        self.assertFalse(first["outcome_sources_pooled"])
        self.assertEqual(first["evidence_cutoff_utc"], "2026-10-13T10:00:00Z")
        reports = {row["outcome_source"]: row for row in first["source_reports"]}
        counterfactual = reports["FORWARD_ABSTENTION_COUNTERFACTUAL"]
        self.assertEqual(counterfactual["treatment"]["independent_episode_count"], 1)
        self.assertEqual(counterfactual["comparator"]["independent_episode_count"], 1)
        self.assertEqual(counterfactual["average_net_r_lift"], 2.0)
        self.assertTrue(counterfactual["sample_gates_met"])
        self.assertTrue(counterfactual["success_gates_met"])
        self.assertEqual(counterfactual["gate_outcome"], "PASS")
        self.assertEqual(reports["FORWARD_SHADOW_ACTION"]["treatment"]["independent_episode_count"], 1)

    def test_locked_quote_pressure_contract_preserves_original_forward_cutover(self):
        source_contract = {
            "source_context_schema": "EUR_AGENT_QUOTE_PRESSURE_CONTEXT_V1",
            "source_arm_id": "RULE_BASELINE",
            "cutover_at_utc": "2026-11-05T20:40:41Z",
            "treatment_classification": "REVERSAL_SUPPORT",
            "comparison_classifications": ["AMBIGUOUS", "BREAKOUT_RISK"],
            "execution_authority": False,
        }
        campaign = {
            "instrument": "EUR_USD",
            "population": {
                "timeframe": "M15",
                "allowed_levels": ["PRIOR_DAY_HIGH"],
                "outcome_horizon_m15_bars": 16,
                "entry_model": "NEXT_M15_OPEN_WITH_DECISION_SPREAD",
                "same_bar_tie_policy": "STOP_FIRST_CONSERVATIVE",
            },
            "exact_specification": {
                "source_contract": source_contract,
                "source_contract_hash": payload_hash(source_contract),
            },
        }
        candidates = {}
        contexts = {}
        outcomes = {}
        for index, decision_time, classification, net_r in (
            (1, "2026-11-05T20:30:00Z", "REVERSAL_SUPPORT", 5.0),
            (2, "2026-11-05T21:00:00Z", "REVERSAL_SUPPORT", 1.0),
            (3, "2026-11-05T21:15:00Z", "AMBIGUOUS", -1.0),
            (4, "2026-11-05T21:30:00Z", "REVERSAL_SUPPORT", 9.0),
        ):
            candidate_id = f"C{index}"
            episode_id = "E2" if index == 4 else f"E{index}"
            candidates[candidate_id] = {
                "candidate_id": candidate_id,
                "episode_id": episode_id,
                "instrument": "EUR_USD",
                "mechanism_class": "OBJECTIVE_LEVEL_FAILED_AUCTION",
                "base_timeframe": "M15",
                "level_signature": "PRIOR_DAY_HIGH",
                "decision_time_utc": decision_time,
            }
            contexts[candidate_id] = {
                "candidate_id": candidate_id,
                "episode_id": episode_id,
                "context_schema": "EUR_AGENT_QUOTE_PRESSURE_CONTEXT_V1",
                "status": "READY",
                "as_of_utc": decision_time,
                "classification": classification,
            }
            outcomes[candidate_id] = {
                "outcome_id": f"O{index}",
                "candidate_id": candidate_id,
                "arm_id": "RULE_BASELINE",
                "observed_at_utc": "2026-11-06T02:00:00Z",
                "outcome_source": "FORWARD_SHADOW_ACTION",
                "realized_net_r": net_r,
                "entry_model": "NEXT_M15_OPEN_WITH_DECISION_SPREAD",
                "horizon_bars": 16,
                "same_bar_tie_policy": "STOP_FIRST_CONSERVATIVE",
            }
        rows = _quote_pressure_eligible_rows(
            {
                "candidates": candidates,
                "quote_pressure_contexts": contexts,
                "outcomes": outcomes,
            },
            campaign,
            "2026-11-06T03:00:00Z",
        )

        self.assertEqual(
            {(row["candidate_id"], row["cohort"]) for row in rows},
            {("C2", "TREATMENT"), ("C3", "COMPARATOR")},
        )

    def test_tick_rate_stall_campaign_uses_frozen_forward_cutover(self):
        source_contract = {
            "source_context_schema": "EUR_AGENT_QUOTE_PRESSURE_CONTEXT_V1",
            "source_arm_id": "RULE_BASELINE",
            "cutover_at_utc": "2026-12-10T03:58:45Z",
            "cohort_rule": {
                "type": "TICK_RATE_BURST_WITHOUT_PRICE_PROGRESS",
                "minimum_quote_activity_per_second": 1.13,
                "maximum_absolute_net_move_pips": 0.25,
                "treatment_label": "BURST_WITHOUT_PROGRESS",
                "comparator_label": "OTHER_FIRST_READY_CONTEXT",
            },
            "execution_authority": False,
        }
        campaign = {
            "instrument": "EUR_USD",
            "population": {
                "timeframe": "M15",
                "allowed_levels": ["PRIOR_DAY_HIGH"],
                "outcome_horizon_m15_bars": 16,
                "entry_model": "NEXT_M15_OPEN_WITH_DECISION_SPREAD",
                "same_bar_tie_policy": "STOP_FIRST_CONSERVATIVE",
            },
            "exact_specification": {
                "source_contract": source_contract,
                "source_contract_hash": payload_hash(source_contract),
            },
        }
        candidates = {}
        contexts = {}
        outcomes = {}
        for index, decision_time, activity, net_move in (
            (1, "2026-12-10T03:50:00Z", 2.0, 0.0),
            (2, "2026-12-10T04:00:00Z", 1.13, 0.25),
            (3, "2026-12-10T04:15:00Z", 1.12, 0.10),
            (4, "2026-12-10T04:30:00Z", 2.00, 0.26),
        ):
            candidate_id = f"TICK_{index}"
            candidates[candidate_id] = {
                "candidate_id": candidate_id,
                "episode_id": f"EP_{index}",
                "instrument": "EUR_USD",
                "mechanism_class": "OBJECTIVE_LEVEL_FAILED_AUCTION",
                "base_timeframe": "M15",
                "level_signature": "PRIOR_DAY_HIGH",
                "decision_time_utc": decision_time,
            }
            contexts[candidate_id] = {
                "candidate_id": candidate_id,
                "episode_id": f"EP_{index}",
                "context_schema": "EUR_AGENT_QUOTE_PRESSURE_CONTEXT_V1",
                "status": "READY",
                "as_of_utc": decision_time,
                "classification": "AMBIGUOUS",
                "quote_activity_per_second": activity,
                "net_move_pips": net_move,
            }
            outcomes[candidate_id] = {
                "outcome_id": f"OUT_{index}",
                "candidate_id": candidate_id,
                "arm_id": "RULE_BASELINE",
                "observed_at_utc": "2026-12-10T10:00:00Z",
                "outcome_source": "FORWARD_ABSTENTION_COUNTERFACTUAL",
                "realized_net_r": 1.0,
                "entry_model": "NEXT_M15_OPEN_WITH_DECISION_SPREAD",
                "horizon_bars": 16,
                "same_bar_tie_policy": "STOP_FIRST_CONSERVATIVE",
            }
        rows = _quote_pressure_eligible_rows(
            {
                "candidates": candidates,
                "quote_pressure_contexts": contexts,
                "outcomes": outcomes,
            },
            campaign,
            "2026-12-10T11:00:00Z",
        )

        self.assertEqual(
            {(row["candidate_id"], row["cohort"], row["cohort_label"]) for row in rows},
            {
                ("TICK_2", "TREATMENT", "BURST_WITHOUT_PROGRESS"),
                ("TICK_3", "COMPARATOR", "OTHER_FIRST_READY_CONTEXT"),
                ("TICK_4", "COMPARATOR", "OTHER_FIRST_READY_CONTEXT"),
            },
        )

    def test_liquidity_vacuum_campaign_uses_locked_outcome_blind_thresholds(self):
        source_contract = {
            "source_context_schema": "EUR_AGENT_QUOTE_PRESSURE_CONTEXT_V1",
            "source_arm_id": "RULE_BASELINE",
            "cutover_at_utc": "2026-12-10T17:22:38Z",
            "cohort_rule": {
                "type": "LIQUIDITY_VACUUM_FAILED_AUCTION",
                "maximum_quote_sample_count": 70,
                "minimum_absolute_net_move_pips": 1.0,
                "minimum_absolute_directional_path_efficiency": 0.13,
                "treatment_label": "LOW_SAMPLE_DIRECTIONAL_DISPLACEMENT",
                "comparator_label": "OTHER_FIRST_READY_CONTEXT",
            },
            "execution_authority": False,
        }
        campaign = {
            "instrument": "EUR_USD",
            "population": {
                "timeframe": "M15",
                "allowed_levels": ["PRIOR_DAY_HIGH"],
                "outcome_horizon_m15_bars": 16,
                "entry_model": "NEXT_M15_OPEN_WITH_DECISION_SPREAD",
                "same_bar_tie_policy": "STOP_FIRST_CONSERVATIVE",
            },
            "exact_specification": {
                "source_contract": source_contract,
                "source_contract_hash": payload_hash(source_contract),
            },
        }
        candidates = {}
        contexts = {}
        outcomes = {}
        for index, sample_count, net_move, efficiency in (
            (1, 70, 1.0, 0.13),
            (2, 71, 2.0, 0.5),
        ):
            candidate_id = f"VAC_{index}"
            decision_time = f"2026-12-10T1{7 + index}:30:00Z"
            candidates[candidate_id] = {
                "candidate_id": candidate_id,
                "episode_id": f"EP_VAC_{index}",
                "instrument": "EUR_USD",
                "mechanism_class": "OBJECTIVE_LEVEL_FAILED_AUCTION",
                "base_timeframe": "M15",
                "level_signature": "PRIOR_DAY_HIGH",
                "decision_time_utc": decision_time,
            }
            contexts[candidate_id] = {
                "candidate_id": candidate_id,
                "episode_id": f"EP_VAC_{index}",
                "context_schema": "EUR_AGENT_QUOTE_PRESSURE_CONTEXT_V1",
                "status": "READY",
                "as_of_utc": decision_time,
                "sample_count": sample_count,
                "net_move_pips": net_move,
                "directional_path_efficiency": efficiency,
            }
            outcomes[candidate_id] = {
                "outcome_id": f"OUT_VAC_{index}",
                "candidate_id": candidate_id,
                "arm_id": "RULE_BASELINE",
                "observed_at_utc": "2026-12-11T00:00:00Z",
                "outcome_source": "FORWARD_ABSTENTION_COUNTERFACTUAL",
                "realized_net_r": 1.0,
                "entry_model": "NEXT_M15_OPEN_WITH_DECISION_SPREAD",
                "horizon_bars": 16,
                "same_bar_tie_policy": "STOP_FIRST_CONSERVATIVE",
            }
        rows = _quote_pressure_eligible_rows(
            {
                "candidates": candidates,
                "quote_pressure_contexts": contexts,
                "outcomes": outcomes,
            },
            campaign,
            "2026-12-11T01:00:00Z",
        )
        self.assertEqual(
            {(row["candidate_id"], row["cohort"]) for row in rows},
            {("VAC_1", "TREATMENT"), ("VAC_2", "COMPARATOR")},
        )

    def test_fully_sampled_negative_result_is_ready_for_rejection_review(self):
        campaign = {
            "review_gates": {
                "minimum_resolved_independent_treatment_episodes": 1,
                "minimum_resolved_independent_comparator_episodes": 1,
                "treatment_average_net_r_must_be_positive": True,
                "primary_lift_must_be_positive": True,
            }
        }
        records = [
            {
                "outcome_source": "FORWARD_TEST",
                "cohort": "TREATMENT",
                "realized_net_r": -1.0,
                "decision_time_utc": "2026-10-13T02:00:00Z",
                "candidate_id": "T1",
                "outcome_id": "OT1",
            },
            {
                "outcome_source": "FORWARD_TEST",
                "cohort": "COMPARATOR",
                "realized_net_r": 1.0,
                "decision_time_utc": "2026-10-13T03:00:00Z",
                "candidate_id": "C1",
                "outcome_id": "OC1",
            },
        ]

        report = _source_reports(records, campaign)[0]

        self.assertTrue(report["sample_gates_met"])
        self.assertFalse(report["success_gates_met"])
        self.assertEqual(report["gate_outcome"], "FAIL")
        self.assertEqual(report["result_interpretation"], "READY_FOR_HUMAN_REVIEW")

    def test_human_review_starts_distinct_confirmatory_epoch(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            registered = register_campaign(self.connection, self._campaign(root)[0])
            approve_campaign(
                self.connection,
                "CAMPAIGN_1",
                expected_payload_hash=registered["campaign_payload_hash"],
                approved_by="CAMERON",
                reason="Exact specification reviewed",
                approved_at_utc="2026-10-13T01:00:00Z",
            )
            self._evidence(root)
            development = run_campaign(
                self.connection,
                "CAMPAIGN_1",
                root,
                evaluated_at_utc="2026-10-13T11:00:00Z",
            )
            review = review_campaign(
                self.connection,
                "CAMPAIGN_1",
                decision="CONTINUE_CONFIRMATORY",
                reviewed_by="CAMERON",
                reason="Continue locked forward confirmation",
                reviewed_at_utc="2026-10-13T11:30:00Z",
            )
            confirmation = run_campaign(
                self.connection,
                "CAMPAIGN_1",
                root,
                evaluated_at_utc="2026-10-13T12:00:00Z",
            )

        self.assertTrue(review["inserted"])
        self.assertNotEqual(development["run_id"], confirmation["run_id"])
        self.assertEqual(confirmation["review_status"], "CONFIRMATORY_ACCRUAL")
        self.assertEqual(confirmation["confirmatory_independent_episode_count"], 0)
        self.assertEqual(confirmation["campaign_review"]["review_id"], review["review_id"])
        self.assertEqual(confirmation["confirmatory_source_reports"], [])

    def test_preapproval_snapshot_records_distinct_evidence_cutoff(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            registered = register_campaign(self.connection, self._campaign(root)[0])
            approve_campaign(
                self.connection,
                "CAMPAIGN_1",
                expected_payload_hash=registered["campaign_payload_hash"],
                approved_by="CAMERON",
                reason="Exact specification reviewed",
                approved_at_utc="2026-10-13T11:00:00Z",
            )
            self._evidence(root)
            result = run_campaign(
                self.connection,
                "CAMPAIGN_1",
                root,
                evaluated_at_utc="2026-10-13T12:00:00Z",
            )
        self.assertEqual(result["evidence_cutoff_utc"], "2026-10-13T10:00:00Z")
        self.assertEqual(result["evaluated_at_utc"], "2026-10-13T11:00:00Z")
        self.assertEqual(result["independent_episode_count"], 0)

    def test_strategy_shadow_uses_non_overlapping_fixed_horizon_episodes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            campaign = campaign_payload()
            campaign["required_data_classes"] = [
                "FORWARD_STRATEGY_SHADOW_EVENTS",
                "FORWARD_STRATEGY_SHADOW_OUTCOMES",
            ]
            campaign["population"] = {
                "source": "EUR_AGENT_STRATEGY_SHADOW_FORWARD_ONLY",
                "mechanism_id": "ORB_REVERSAL",
                "setup_id": "OPENING_RANGE_SWEEP_CLOSE_INSIDE_DST_SAFE_V2",
                "comparator_setup_id": "OPENING_RANGE_BREAKOUT_CONTROL_V2",
                "timeframe": "M15",
                "outcome_horizon_m15_bars": 16,
                "entry_model": "NEXT_M15_OPEN_WITH_DECISION_SPREAD",
                "same_bar_tie_policy": "STOP_FIRST_CONSERVATIVE",
            }
            campaign["review_gates"] = {
                "minimum_resolved_independent_treatment_episodes": 1,
                "minimum_resolved_independent_comparator_episodes": 0,
                "treatment_average_net_r_must_be_positive": False,
                "primary_lift_must_be_positive": False,
                "minimum_treatment_positive_net_r_rate": 0.5,
                "minimum_each_half_average_net_r": 0.0,
            }
            campaign_path = root / "strategy_campaign.json"
            campaign_path.write_text(json.dumps(campaign), encoding="utf-8")
            registered = register_campaign(self.connection, campaign_path)
            approve_campaign(
                self.connection,
                "CAMPAIGN_1",
                expected_payload_hash=registered["campaign_payload_hash"],
                approved_by="CAMERON",
                reason="Exact strategy-shadow specification reviewed",
                approved_at_utc="2026-10-13T01:00:00Z",
            )
            event_times = [
                "2026-10-13T02:00:00Z",
                "2026-10-13T03:00:00Z",
                "2026-10-13T06:00:00Z",
            ]
            events = []
            outcomes = []
            for index, decision_time in enumerate(event_times, start=1):
                for cohort, setup_id, net_r in (
                    ("T", "OPENING_RANGE_SWEEP_CLOSE_INSIDE_DST_SAFE_V2", 1.0),
                    ("C", "OPENING_RANGE_BREAKOUT_CONTROL_V2", -1.0),
                ):
                    event_id = f"SE{index}{cohort}"
                    events.append(
                        {
                            "event_id": event_id,
                            "mechanism_id": "ORB_REVERSAL",
                            "setup_id": setup_id,
                            "instrument": "EUR_USD",
                            "direction": "SHORT" if cohort == "T" else "LONG",
                            "decision_time_utc": decision_time,
                            "base_timeframe": "M15",
                        }
                    )
                    outcomes.append(
                        {
                            "outcome_id": f"SO{index}{cohort}",
                            "event_id": event_id,
                            "observed_at_utc": "2026-10-13T10:00:00Z",
                            "realized_net_r": net_r,
                            "entry_model": "NEXT_M15_OPEN_WITH_DECISION_SPREAD",
                            "horizon_bars": 16,
                            "same_bar_tie_policy": "STOP_FIRST_CONSERVATIVE",
                        }
                    )
            payload = {
                "schema": "FX_RESEARCH_EVIDENCE_PAYLOAD_V1",
                "manifest_id": "STRATEGY_EVIDENCE_TEST",
                "data_classes": campaign["required_data_classes"],
                "strategy_shadow_event_facts": events,
                "strategy_shadow_outcome_facts": outcomes,
            }
            payload_path = root / "STRATEGY_EVIDENCE_TEST.payload.json.gz"
            with gzip.open(payload_path, "wt", encoding="utf-8") as handle:
                json.dump(payload, handle)
            manifest = {
                "manifest_id": "STRATEGY_EVIDENCE_TEST",
                "schema": "FX_RESEARCH_EVIDENCE_EXPORT_V1",
                "created_at_utc": "2026-10-13T10:00:00Z",
                "source_system": "EUR_AGENT_FORWARD_EVIDENCE",
                "instrument": "EUR_USD",
                "window_start_utc": event_times[0],
                "window_end_utc": "2026-10-13T10:00:00Z",
                "payload_sha256": hashlib.sha256(payload_path.read_bytes()).hexdigest(),
                "payload_path": payload_path.name,
                "freshness_status": "FRESH",
                "gap_status": "COMPLETE",
                "data_classes": payload["data_classes"],
            }
            manifest_path = root / "STRATEGY_EVIDENCE_TEST.manifest.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            register_manifest(self.connection, manifest_path)
            result = run_campaign(
                self.connection,
                "CAMPAIGN_1",
                root,
                evaluated_at_utc="2026-10-13T10:00:00Z",
            )

        self.assertEqual(result["eligible_candidate_count_before_episode_deduplication"], 6)
        self.assertEqual(result["unique_episode_id_count"], 6)
        self.assertEqual(result["independent_episode_count"], 4)
        self.assertEqual(
            result["independence_policy"],
            "FIRST_EVENT_PER_NON_OVERLAPPING_FIXED_OUTCOME_HORIZON",
        )
        report = result["source_reports"][0]
        self.assertEqual(report["treatment"]["independent_episode_count"], 2)
        self.assertEqual(report["comparator"]["independent_episode_count"], 2)
        self.assertEqual(report["average_net_r_lift"], 2.0)
        self.assertTrue(report["treatment_positive_rate_gate"])
        self.assertTrue(report["treatment_temporal_stability_gate"])

    def test_strategy_shadow_can_predeclare_session_treatment_and_control(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            campaign = campaign_payload()
            campaign["required_data_classes"] = [
                "FORWARD_STRATEGY_SHADOW_EVENTS",
                "FORWARD_STRATEGY_SHADOW_OUTCOMES",
            ]
            campaign["population"] = {
                "source": "EUR_AGENT_STRATEGY_SHADOW_FORWARD_ONLY",
                "mechanism_id": "HTF_ALIGNED_TREND_PULLBACK_CONTINUATION",
                "setup_id": "H1_H4_ALIGNED_M15_EMA_PULLBACK_V1",
                "timeframe": "M15",
                "outcome_horizon_m15_bars": 16,
                "entry_model": "NEXT_M15_OPEN_WITH_DECISION_SPREAD",
                "same_bar_tie_policy": "STOP_FIRST_CONSERVATIVE",
            }
            campaign["exact_specification"]["cohort_rule"] = {
                "type": "SESSION_BUCKET_MEMBERSHIP",
                "treatment_session_buckets": ["ASIA", "LONDON"],
                "comparator_session_buckets": ["NY_AFTERNOON"],
            }
            campaign["review_gates"] = {
                "minimum_resolved_independent_treatment_episodes": 1,
                "minimum_resolved_independent_comparator_episodes": 1,
                "treatment_average_net_r_must_be_positive": True,
                "primary_lift_must_be_positive": True,
            }
            campaign_path = root / "session_campaign.json"
            campaign_path.write_text(json.dumps(campaign), encoding="utf-8")
            registered = register_campaign(self.connection, campaign_path)
            approve_campaign(
                self.connection,
                "CAMPAIGN_1",
                expected_payload_hash=registered["campaign_payload_hash"],
                approved_by="CAMERON",
                reason="Session cohorts locked before forward collection",
                approved_at_utc="2026-10-13T01:00:00Z",
            )
            events = []
            outcomes = []
            for index, (session, net_r) in enumerate(
                (("ASIA", 1.5), ("NY_AFTERNOON", -1.0), ("UNMAPPED", 1.5)),
                start=1,
            ):
                event_id = f"SESSION_{index}"
                events.append(
                    {
                        "event_id": event_id,
                        "mechanism_id": "HTF_ALIGNED_TREND_PULLBACK_CONTINUATION",
                        "setup_id": "H1_H4_ALIGNED_M15_EMA_PULLBACK_V1",
                        "instrument": "EUR_USD",
                        "direction": "LONG",
                        "decision_time_utc": f"2026-10-13T0{index + 1}:00:00Z",
                        "base_timeframe": "M15",
                        "feature_packet": {"session_bucket": session},
                    }
                )
                outcomes.append(
                    {
                        "outcome_id": f"SESSION_OUTCOME_{index}",
                        "event_id": event_id,
                        "observed_at_utc": "2026-10-13T10:00:00Z",
                        "realized_net_r": net_r,
                        "entry_model": "NEXT_M15_OPEN_WITH_DECISION_SPREAD",
                        "horizon_bars": 16,
                        "same_bar_tie_policy": "STOP_FIRST_CONSERVATIVE",
                    }
                )
            payload = {
                "schema": "FX_RESEARCH_EVIDENCE_PAYLOAD_V1",
                "manifest_id": "SESSION_EVIDENCE_TEST",
                "data_classes": campaign["required_data_classes"],
                "strategy_shadow_event_facts": events,
                "strategy_shadow_outcome_facts": outcomes,
            }
            payload_path = root / "SESSION_EVIDENCE_TEST.payload.json.gz"
            with gzip.open(payload_path, "wt", encoding="utf-8") as handle:
                json.dump(payload, handle)
            manifest = {
                "manifest_id": "SESSION_EVIDENCE_TEST",
                "schema": "FX_RESEARCH_EVIDENCE_EXPORT_V1",
                "created_at_utc": "2026-10-13T10:00:00Z",
                "source_system": "EUR_AGENT_FORWARD_EVIDENCE",
                "instrument": "EUR_USD",
                "window_start_utc": "2026-10-13T02:00:00Z",
                "window_end_utc": "2026-10-13T10:00:00Z",
                "payload_sha256": hashlib.sha256(payload_path.read_bytes()).hexdigest(),
                "payload_path": payload_path.name,
                "freshness_status": "FRESH",
                "gap_status": "COMPLETE",
                "data_classes": payload["data_classes"],
            }
            manifest_path = root / "SESSION_EVIDENCE_TEST.manifest.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            register_manifest(self.connection, manifest_path)
            result = run_campaign(
                self.connection,
                "CAMPAIGN_1",
                root,
                evaluated_at_utc="2026-10-13T10:00:00Z",
            )

        report = result["source_reports"][0]
        self.assertEqual(result["eligible_candidate_count_before_episode_deduplication"], 2)
        self.assertEqual(report["treatment"]["independent_episode_count"], 1)
        self.assertEqual(report["comparator"]["independent_episode_count"], 1)
        self.assertEqual(report["average_net_r_lift"], 2.5)
        self.assertTrue(report["sample_gates_met"])


if __name__ == "__main__":
    unittest.main()
