import unittest

from fx_research_agent.bond_spread_catchup import (
    gate,
    robust_z,
    summarize,
    validation_gate_v2,
)


class BondSpreadCatchupTest(unittest.TestCase):
    def test_robust_z_uses_median_absolute_deviation(self):
        history = [-0.02, -0.01, 0.0, 0.01, 0.02]
        self.assertGreater(robust_z(0.10, history), 3.0)

    def test_summary_tracks_months_and_tail(self):
        events = [
            {"decision_time_utc": "2018-01-01T00:00:00Z", "treatment": {"net_r": 1.0}},
            {"decision_time_utc": "2018-02-01T00:00:00Z", "treatment": {"net_r": -0.5}},
        ]
        result = summarize(events, "treatment")
        self.assertEqual(result["count"], 2)
        self.assertEqual(result["calendar_month_count"], 2)
        self.assertEqual(result["worst_month"], "2018-02")
        self.assertEqual(result["worst_month_event_count"], 1)

    def test_gate_requires_edge_over_both_controls(self):
        treatment = {
            "count": 60,
            "average_net_r": 0.2,
            "median_net_r": 0.1,
            "positive_net_r_rate": 0.5,
            "positive_month_rate": 0.6,
            "worst_month_average_net_r": -0.2,
            "top_five_percent_positive_r_contribution_fraction": 0.4,
        }
        control = {"average_net_r": 0.05}
        gates = {
            "minimum_development_events": 60,
            "minimum_average_net_r": 0.1,
            "minimum_median_net_r_exclusive": 0.0,
            "minimum_positive_net_r_rate": 0.45,
            "minimum_positive_month_rate": 0.55,
            "minimum_worst_month_average_net_r": -0.35,
            "maximum_top_five_percent_positive_r_contribution_fraction": 0.5,
            "minimum_average_net_r_lift_over_each_control": 0.1,
        }
        checks = gate(
            treatment, control, control, gates, "minimum_development_events"
        )
        self.assertTrue(all(checks.values()))

    def test_v2_gate_combines_base_and_tail_policy(self):
        treatment = {
            "count": 80,
            "average_net_r": 0.2,
            "median_net_r": 0.1,
            "positive_net_r_rate": 0.5,
            "positive_month_rate": 0.6,
            "calendar_month_count": 30,
            "top_five_percent_positive_r_contribution_fraction": 0.4,
        }
        control = {"average_net_r": 0.05}
        gates = {
            "minimum_events": 60,
            "minimum_average_net_r": 0.1,
            "minimum_median_net_r_exclusive": 0.0,
            "minimum_positive_net_r_rate": 0.45,
            "minimum_positive_month_rate": 0.55,
            "minimum_calendar_months_with_events": 24,
            "maximum_top_five_percent_positive_r_contribution_fraction": 0.5,
            "minimum_average_net_r_lift_over_each_control": 0.1,
        }
        tail_metrics = {
            "eligible_tail_month_count": 12,
            "worst_eligible_month_average_net_r": -0.5,
            "worst_rolling_event_average_net_r": -0.6,
        }
        policy = {
            "eligible_month_tail": {
                "minimum_eligible_month_count": 12,
                "minimum_worst_eligible_month_average_net_r": -0.75,
            },
            "event_sequence_tail": {
                "minimum_worst_rolling_event_average_net_r": -0.75,
            },
        }
        checks = validation_gate_v2(
            treatment, control, control, gates, tail_metrics, policy
        )
        self.assertTrue(all(checks.values()))


if __name__ == "__main__":
    unittest.main()
