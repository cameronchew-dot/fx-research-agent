import unittest

import pandas as pd

from fx_research_agent.cme_open_interest_research import _trade_outcome


class CmeOpenInterestResearchTests(unittest.TestCase):
    def test_same_bar_stop_and_target_uses_stop_first(self) -> None:
        bars = pd.DataFrame([{
            "event_time_utc": pd.Timestamp("2026-01-05T23:00:00Z"),
            "adjusted_open": 1.1000,
            "adjusted_high": 1.1020,
            "adjusted_low": 1.0980,
            "adjusted_close": 1.1010,
        }])
        result = _trade_outcome(bars, "LONG", 0.0010, 1.5, 0.00014)
        self.assertEqual(result["exit_reason"], "STOP")
        self.assertEqual(result["gross_r"], -1.0)
        self.assertEqual(result["net_r"], -1.14)

    def test_horizon_outcome_deducts_frozen_cost(self) -> None:
        bars = pd.DataFrame([{
            "event_time_utc": pd.Timestamp("2026-01-05T23:00:00Z"),
            "adjusted_open": 1.1000,
            "adjusted_high": 1.1008,
            "adjusted_low": 1.0998,
            "adjusted_close": 1.1005,
        }])
        result = _trade_outcome(bars, "LONG", 0.0010, 1.5, 0.00014)
        self.assertEqual(result["exit_reason"], "HORIZON")
        self.assertAlmostEqual(result["gross_r"], 0.5)
        self.assertAlmostEqual(result["net_r"], 0.36)


if __name__ == "__main__":
    unittest.main()
