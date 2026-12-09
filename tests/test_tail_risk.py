import unittest

from fx_research_agent.tail_risk import tail_risk_gate, tail_risk_metrics


def event(month, day, value):
    return {
        "decision_time_utc": f"{month}-{day:02d}T00:00:00Z",
        "treatment": {"net_r": value},
    }


class TailRiskTest(unittest.TestCase):
    def test_sparse_month_cannot_be_hard_tail_month(self):
        events = [event("2020-01", 1, -1.0)]
        events += [event("2020-02", day, value) for day, value in enumerate([0.5, -0.2, 0.4], 1)]
        metrics = tail_risk_metrics(
            events,
            "treatment",
            minimum_events_per_month=3,
            rolling_event_window=3,
        )
        self.assertEqual(metrics["sparse_month_count"], 1)
        self.assertEqual(metrics["worst_eligible_month"], "2020-02")

    def test_rolling_window_crosses_calendar_boundaries(self):
        events = [
            event("2020-01", 30, -1.0),
            event("2020-01", 31, -1.0),
            event("2020-02", 1, -1.0),
        ]
        metrics = tail_risk_metrics(
            events,
            "treatment",
            minimum_events_per_month=3,
            rolling_event_window=3,
        )
        self.assertEqual(metrics["worst_rolling_event_average_net_r"], -1.0)

    def test_gate_requires_month_and_sequence_tail(self):
        metrics = {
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
        self.assertTrue(all(tail_risk_gate(metrics, policy).values()))


if __name__ == "__main__":
    unittest.main()
