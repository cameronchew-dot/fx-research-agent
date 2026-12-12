import tempfile
import unittest
from datetime import date
from pathlib import Path

import pandas as pd

from fx_research_agent.cme_open_interest_state import derive_daily_state, session_open_utc
from fx_research_agent.batches import load_batch


class CmeOpenInterestStateTests(unittest.TestCase):
    def test_future_update_cannot_leak_into_session_state(self) -> None:
        schedule = pd.DataFrame([{
            "session_date": date(2026, 7, 7),
            "selected_from_session": date(2026, 7, 6),
            "selected_symbol": "6EU6",
        }])
        cutoff = session_open_utc(date(2026, 7, 7))
        statistics = pd.DataFrame([
            {"available_at_utc": cutoff - pd.Timedelta(hours=2), "reference_time_utc": "2026-07-04T00:00:00Z", "source_symbol": "6EU6", "quantity": 100.0},
            {"available_at_utc": cutoff - pd.Timedelta(hours=1), "reference_time_utc": "2026-07-05T00:00:00Z", "source_symbol": "6EU6", "quantity": 120.0},
            {"available_at_utc": cutoff + pd.Timedelta(minutes=1), "reference_time_utc": "2026-07-06T00:00:00Z", "source_symbol": "6EU6", "quantity": 999.0},
        ])
        result = derive_daily_state(schedule, statistics, "6E")
        self.assertEqual(len(result), 1)
        self.assertEqual(result.iloc[0]["current_open_interest"], 120.0)
        self.assertEqual(result.iloc[0]["open_interest_change"], 20.0)
        self.assertLess(result.iloc[0]["current_available_at_utc"], cutoff)

    def test_contract_roll_does_not_mix_open_interest_between_symbols(self) -> None:
        schedule = pd.DataFrame([{
            "session_date": date(2026, 7, 7),
            "selected_from_session": date(2026, 7, 6),
            "selected_symbol": "6EU6",
        }])
        statistics = pd.DataFrame([
            {"available_at_utc": "2026-07-05T12:00:00Z", "reference_time_utc": "2026-07-04T00:00:00Z", "source_symbol": "6EM6", "quantity": 5000.0},
            {"available_at_utc": "2026-07-05T13:00:00Z", "reference_time_utc": "2026-07-04T00:00:00Z", "source_symbol": "6EU6", "quantity": 100.0},
            {"available_at_utc": "2026-07-06T13:00:00Z", "reference_time_utc": "2026-07-05T00:00:00Z", "source_symbol": "6EU6", "quantity": 110.0},
        ])
        result = derive_daily_state(schedule, statistics, "6E")
        self.assertEqual(result.iloc[0]["open_interest_change"], 10.0)

    def test_residual_batch_is_single_hypothesis_and_inert(self) -> None:
        payload = load_batch(Path("config/batches/eur_idiosyncratic_residual_reversion_v1.json"))
        self.assertEqual(payload["maximum_active_campaigns"], 1)
        self.assertEqual(len(payload["campaign_ids"]), 1)
        self.assertFalse(payload["authority"]["automatic_promotion"])


if __name__ == "__main__":
    unittest.main()
