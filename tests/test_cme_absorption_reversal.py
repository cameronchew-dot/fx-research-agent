import unittest

from fx_research_agent.cme_absorption_reversal import gate, score_candidates, summarize


class CmeAbsorptionReversalTest(unittest.TestCase):
    def test_summary_tracks_tail_contribution(self):
        events = [
            {"decision_time_utc": "2025-01-01T00:00:00Z", "treatment": {"net_r": 1.0}},
            {"decision_time_utc": "2025-02-01T00:00:00Z", "treatment": {"net_r": 0.5}},
            {"decision_time_utc": "2025-02-02T00:00:00Z", "treatment": {"net_r": -0.5}},
        ]
        result = summarize(events, "treatment")
        self.assertEqual(result["count"], 3)
        self.assertGreater(result["top_five_percent_positive_r_contribution_fraction"], 0.0)

    def test_gate_requires_both_controls(self):
        treatment = {"count": 60, "average_net_r": 0.2, "median_net_r": 0.1, "positive_net_r_rate": 0.5, "positive_month_rate": 0.6, "worst_month_average_net_r": -0.2, "top_five_percent_positive_r_contribution_fraction": 0.4}
        control = {"average_net_r": 0.05}
        gates = {"minimum_development_events": 60, "minimum_average_net_r": 0.1, "minimum_median_net_r_exclusive": 0.0, "minimum_positive_net_r_rate": 0.45, "minimum_positive_month_rate": 0.55, "minimum_worst_month_average_net_r": -0.35, "maximum_top_five_percent_positive_r_contribution_fraction": 0.5, "minimum_average_net_r_lift_over_each_control": 0.1}
        self.assertTrue(all(gate(treatment, control, control, gates, "minimum_development_events").values()))

    def test_candidate_scoring_removes_internal_fields(self):
        import pandas as pd

        index = pd.date_range("2025-01-01", periods=4, freq="15min", tz="UTC")
        bars = pd.DataFrame(
            {
                "open": [1.1] * 4,
                "high": [1.101] * 4,
                "low": [1.099] * 4,
                "close": [1.1] * 4,
            },
            index=index,
        )
        candidate = {
            "event_id": "event-1",
            "decision_time_utc": index[0].isoformat(),
            "stop_pips": 5.0,
            "_entry_position": 1,
            "_direction": 1,
        }
        geometry = {
            "maximum_horizon_m15_bars": 2,
            "target_r": 1.5,
            "fixed_round_trip_cost_pips": 1.5,
        }
        result = score_candidates([candidate], bars, geometry)
        self.assertNotIn("_entry_position", result[0])
        self.assertIn("treatment", result[0])


if __name__ == "__main__":
    unittest.main()
