import json
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from fx_research_agent.cme_bearish_oi_forward import evaluate_forward_rows


ROOT = Path(__file__).resolve().parents[1]


def _campaign():
    return json.loads(
        (
            ROOT
            / "config"
            / "campaigns"
            / "eur_cme_bearish_price_oi_build_forward_v2.json"
        ).read_text()
    )


def _fixtures(*, rising_oi=True, tied_bar=False, second_signal=False):
    start = date(2026, 10, 15)
    dates = [start + timedelta(days=index) for index in range(75)]
    bars = []
    for index, session_date in enumerate(dates):
        open_, high, low, close = 100.0, 100.5, 99.5, 100.0
        if index in ({64, 66} if second_signal else {64}):
            high, low, close = 100.2, 99.2, 99.4
        if index == 65:
            high = 101.1 if tied_bar else 100.1
            low, close = 98.4, 100.0
        bars.append(
            {
                "event_time_utc": pd.Timestamp(
                    datetime.combine(session_date, datetime.min.time(), tzinfo=timezone.utc)
                ),
                "session_date": session_date,
                "adjusted_open": open_,
                "adjusted_high": high,
                "adjusted_low": low,
                "adjusted_close": close,
            }
        )
    oi = []
    for index in range(1, len(dates)):
        change = 10.0
        if index == 65:
            change = 10.0 if rising_oi else 0.0
        if second_signal and index == 67:
            change = 10.0
        decision = pd.Timestamp(
            datetime.combine(dates[index], datetime.min.time(), tzinfo=timezone.utc)
        )
        oi.append(
            {
                "entry_session_date": dates[index],
                "entry_session_open_utc": decision,
                "signal_session_date": dates[index - 1],
                "selected_symbol": "6EZ6",
                "current_available_at_utc": decision - pd.Timedelta(hours=1),
                "open_interest_change": change,
                "absolute_open_interest_change": abs(change),
            }
        )
    return pd.DataFrame(bars), pd.DataFrame(oi), dates


class CmeBearishOiForwardEvaluatorTests(unittest.TestCase):
    def _evaluate(self, **fixture_options):
        bars, oi, dates = _fixtures(**fixture_options)
        campaign = _campaign()
        approval = pd.Timestamp(dates[62], tz="UTC").isoformat()
        evaluated = pd.Timestamp(dates[-1] + timedelta(days=1), tz="UTC").isoformat()
        return evaluate_forward_rows(
            bars,
            oi,
            campaign,
            approval_time_utc=approval,
            evaluated_at_utc=evaluated,
        )

    def test_rising_oi_large_down_session_creates_short_and_paired_long(self):
        result = self._evaluate(rising_oi=True)
        self.assertEqual(result["summaries"]["TREATMENT"]["priced_episode_count"], 1)
        self.assertEqual(
            result["summaries"]["OPPOSITE_DIRECTION_SAME_EVENT"]["priced_episode_count"],
            1,
        )
        event = result["records"]["TREATMENT"][0]
        self.assertEqual(event["exit_reason"], "TARGET")
        self.assertGreater(event["net_r"], 1.49)
        self.assertEqual(
            result["summaries"][
                "MATCHED_LARGE_DOWN_SESSION_WITHOUT_RISING_OI_CONFIRMATION"
            ]["priced_episode_count"],
            0,
        )

    def test_nonconfirming_oi_goes_only_to_locked_matched_control(self):
        result = self._evaluate(rising_oi=False)
        self.assertEqual(result["summaries"]["TREATMENT"]["priced_episode_count"], 0)
        self.assertEqual(
            result["summaries"][
                "MATCHED_LARGE_DOWN_SESSION_WITHOUT_RISING_OI_CONFIRMATION"
            ]["priced_episode_count"],
            1,
        )

    def test_same_bar_stop_and_target_uses_conservative_stop_first(self):
        result = self._evaluate(rising_oi=True, tied_bar=True)
        event = result["records"]["TREATMENT"][0]
        self.assertEqual(event["exit_reason"], "STOP")
        self.assertLess(event["net_r"], -1.0)

    def test_three_session_nonoverlap_keeps_first_treatment(self):
        result = self._evaluate(rising_oi=True, second_signal=True)
        self.assertEqual(result["summaries"]["TREATMENT"]["priced_episode_count"], 1)
        self.assertEqual(result["exclusions"]["TREATMENT_OVERLAPPING_HORIZON"], 1)


if __name__ == "__main__":
    unittest.main()
