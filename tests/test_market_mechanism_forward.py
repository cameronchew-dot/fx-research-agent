import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fx_research_agent.market_mechanism_forward import (
    evaluate_breadth,
    evaluate_spread_normalization,
)


ROOT = Path(__file__).resolve().parents[1]


def iso(value):
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def candle_rows(prices, instrument, start):
    rows = []
    previous = prices[0]
    for index, close in enumerate(prices):
        stamp = start + timedelta(minutes=15 * index)
        open_ = previous
        rows.append(
            {
                "instrument": instrument,
                "granularity": "M15",
                "candle_time_utc": iso(stamp),
                "candle_end_time_utc": iso(stamp + timedelta(minutes=15)),
                "open": open_,
                "high": max(open_, close) + 0.0002,
                "low": min(open_, close) - 0.0002,
                "close": close,
                "volume": 100,
            }
        )
        previous = close
    return rows


def spread_rows(count, start, *, shock_index=None, shock=2.5):
    rows = []
    for index in range(count):
        stamp = start + timedelta(minutes=15 * index + 14)
        rows.append(
            {
                "instrument": "EUR_USD",
                "sample_time_utc": iso(stamp),
                "spread_pips": shock if index == shock_index else 1.0,
                "tradeable": True,
                "pricing_status": "OK",
            }
        )
    return rows


class MarketMechanismForwardTests(unittest.TestCase):
    def setUp(self):
        self.start = datetime(2026, 12, 1, tzinfo=timezone.utc)

    def campaign(self, name):
        return json.loads((ROOT / "config" / "campaigns" / name).read_text())

    def test_spread_shock_waits_for_normalization_then_fades(self):
        prices = [1.1000] * 130
        prices[110] = 1.1006
        prices[111] = 1.1006
        prices[112] = 1.0997
        campaign = self.campaign("eur_spread_shock_normalization_reversal_v1.json")
        result = evaluate_spread_normalization(
            {
                "candles": candle_rows(prices, "EUR_USD", self.start),
                "spreads": spread_rows(130, self.start, shock_index=110),
            },
            campaign,
            approval_time_utc=iso(self.start + timedelta(minutes=15 * 100)),
            evaluated_at_utc=iso(self.start + timedelta(minutes=15 * 129)),
        )
        self.assertEqual(result["summaries"]["TREATMENT"]["priced_episode_count"], 1)
        self.assertEqual(result["records"]["TREATMENT"][0]["direction"], "SHORT")
        self.assertEqual(
            result["records"]["TREATMENT"][0]["decision_time_utc"],
            iso(self.start + timedelta(minutes=15 * 112)),
        )

    def test_synthetic_eur_cross_breadth_selects_lagged_long(self):
        count = 130
        eur = [1.1000] * count
        gbp = [1.2500] * count
        jpy = [145.0000] * count
        gbp[110:] = [1.2470] * (count - 110)
        jpy[110:] = [145.3000] * (count - 110)
        eur[112:] = [1.1010] * (count - 112)
        campaign = self.campaign("eur_synthetic_cross_breadth_catchup_v1.json")
        result = evaluate_breadth(
            {
                "EUR_USD": {"candles": candle_rows(eur, "EUR_USD", self.start), "spreads": spread_rows(count, self.start)},
                "GBP_USD": {"candles": candle_rows(gbp, "GBP_USD", self.start), "spreads": []},
                "USD_JPY": {"candles": candle_rows(jpy, "USD_JPY", self.start), "spreads": []},
            },
            campaign,
            approval_time_utc=iso(self.start + timedelta(minutes=15 * 100)),
            evaluated_at_utc=iso(self.start + timedelta(minutes=15 * 129)),
        )
        self.assertEqual(result["summaries"]["TREATMENT"]["priced_episode_count"], 1)
        self.assertEqual(result["records"]["TREATMENT"][0]["direction"], "LONG")

    def test_ex_eur_usd_breadth_selects_lagged_short(self):
        count = 130
        eur = [1.1000] * count
        gbp = [1.2500] * count
        aud = [0.6600] * count
        jpy = [145.0000] * count
        gbp[110:] = [1.2470] * (count - 110)
        aud[110:] = [0.6570] * (count - 110)
        jpy[110:] = [145.3000] * (count - 110)
        eur[112:] = [1.0990] * (count - 112)
        campaign = self.campaign("eur_usd_major_breadth_catchup_v1.json")
        result = evaluate_breadth(
            {
                "EUR_USD": {"candles": candle_rows(eur, "EUR_USD", self.start), "spreads": spread_rows(count, self.start)},
                "GBP_USD": {"candles": candle_rows(gbp, "GBP_USD", self.start), "spreads": []},
                "AUD_USD": {"candles": candle_rows(aud, "AUD_USD", self.start), "spreads": []},
                "USD_JPY": {"candles": candle_rows(jpy, "USD_JPY", self.start), "spreads": []},
            },
            campaign,
            approval_time_utc=iso(self.start + timedelta(minutes=15 * 100)),
            evaluated_at_utc=iso(self.start + timedelta(minutes=15 * 129)),
        )
        self.assertEqual(result["summaries"]["TREATMENT"]["priced_episode_count"], 1)
        self.assertEqual(result["records"]["TREATMENT"][0]["direction"], "SHORT")


if __name__ == "__main__":
    unittest.main()
