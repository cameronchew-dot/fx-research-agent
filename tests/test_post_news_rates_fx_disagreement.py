import unittest

import pandas as pd

from fx_research_agent.post_news_rates_fx_disagreement import build_candidates


class PostNewsRatesFxDisagreementTest(unittest.TestCase):
    def test_rates_direction_is_opposite_spread_when_spot_disagrees(self):
        index = pd.date_range("2024-01-01T13:00:00Z", periods=43, freq="24h")
        frame = pd.DataFrame(
            {
                "spot_open": [1.10] * 43,
                "spot_high": [1.102] * 43,
                "spot_low": [1.098] * 43,
                "spot_close": [1.10] * 42 + [1.101],
                "de_open": [100.0] * 43,
                "de_close": [
                    100.0 + (0.01 if index % 2 else -0.01)
                    for index in range(42)
                ] + [100.20],
                "us_open": [100.0] * 43,
                "us_close": [100.0] * 43,
                "spot_atr": [0.0015] * 43,
            },
            index=index,
        )
        frame = pd.concat(
            [frame, pd.DataFrame([frame.iloc[-1]], index=[index[-1] + pd.Timedelta(hours=1)])]
        ).sort_index()
        calendar = {
            "events": [
                {
                    "scheduled_at_utc": "2024-02-12T13:30:00Z",
                    "release_ids": [10],
                    "release_names": ["Consumer Price Index"],
                }
            ]
        }
        contract = {
            "population": {"timezone": "America/New_York"},
            "signal": {
                "same_new_york_local_hour_baseline_observations": 40,
                "absolute_rates_proxy_move_pct_minimum": 0.03,
                "robust_z_minimum_absolute": 1.5,
                "absolute_spot_initial_move_pips_minimum": 3.0,
            },
            "execution_geometry": {
                "minimum_stop_pips": 12.0,
                "atr_stop_multiple": 1.0,
                "maximum_horizon_h1_bars": 6,
            },
        }
        candidates, funnel = build_candidates(frame, calendar, contract)
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["direction"], "SHORT")
        self.assertEqual(funnel["rates_fx_disagreement_events"], 1)


if __name__ == "__main__":
    unittest.main()
