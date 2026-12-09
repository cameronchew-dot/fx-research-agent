import unittest
from datetime import datetime, timezone

import pandas as pd

from fx_research_agent.family_garch_cme_htf_v1 import cme_context, context_tokens


class FamilyGarchCmeHtfV1Test(unittest.TestCase):
    def test_context_tokens_include_predeclared_interactions(self):
        row = {
            "direction": "LONG",
            "htf_garch": {"volatility_state": "LOW", "volatility_percentile_past_only": 0.2, "alpha": 0.05, "beta": 0.9},
            "htf_cme": {"direction": "UP", "range_ratio": "NORMAL", "volume_ratio": "HIGH", "close_location": "UPPER", "trend_3bar": "UP", "roll_session": False},
        }
        tokens = context_tokens(row)
        self.assertIn("joint_volatility=LOW|NORMAL", tokens)
        self.assertIn("signal_cme_direction=LONG|UP", tokens)
        self.assertIn("garch_persistence=NORMAL", tokens)

    def test_closed_market_windows_are_skipped(self):
        times = pd.to_datetime([
            "2026-01-01T00:00:00Z", "2026-01-01T04:00:00Z",
            "2026-01-01T12:00:00Z", "2026-01-01T16:00:00Z",
        ])
        frame = pd.DataFrame({
            "adjusted_open": [1.0, 1.1, 1.2, 1.3], "adjusted_high": [1.1, 1.2, 1.3, 1.4],
            "adjusted_low": [0.9, 1.0, 1.1, 1.2], "adjusted_close": [1.05, 1.15, 1.25, 1.35],
            "volume": [10, 10, 10, 10], "roll_session": [False] * 4,
        }, index=times)
        result = cme_context(
            frame, datetime(2026, 1, 1, 20, tzinfo=timezone.utc),
            hours=4, baseline_windows=2, maximum_lookback_windows=4,
        )
        self.assertIsNotNone(result)


if __name__ == "__main__":
    unittest.main()
