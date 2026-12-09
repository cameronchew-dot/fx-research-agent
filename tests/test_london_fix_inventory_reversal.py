import unittest

from fx_research_agent.london_fix_inventory_reversal import gate, summarize


class LondonFixInventoryReversalTest(unittest.TestCase):
    def test_summary_and_controls_are_separate(self):
        events = [
            {"local_date": "2025-01-01", "treatment": {"net_r": 1.0}},
            {"local_date": "2025-02-01", "treatment": {"net_r": -0.5}},
        ]
        result = summarize(events, "treatment")
        self.assertEqual(result["count"], 2)
        self.assertEqual(result["average_net_r"], 0.25)
        self.assertEqual(result["calendar_month_count"], 2)

    def test_gate_requires_edge_over_both_controls(self):
        treatment = {"count": 60, "average_net_r": 0.2, "median_net_r": 0.1, "positive_net_r_rate": 0.5, "positive_month_rate": 0.6, "worst_month_average_net_r": -0.2}
        control = {"average_net_r": 0.05}
        gates = {"minimum_development_events": 60, "minimum_average_net_r": 0.1, "minimum_median_net_r_exclusive": 0.0, "minimum_positive_net_r_rate": 0.45, "minimum_positive_month_rate": 0.55, "minimum_worst_month_average_net_r": -0.35, "minimum_average_net_r_lift_over_each_control": 0.1}
        self.assertTrue(all(gate(treatment, control, control, gates, minimum_count_key="minimum_development_events").values()))


if __name__ == "__main__":
    unittest.main()
