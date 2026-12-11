import json
import math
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

    def test_eur_idiosyncratic_residual_fades_only_after_approval(self):
        count = 100
        prices = {
            "EUR_USD": [1.1000],
            "GBP_USD": [1.2500],
            "AUD_USD": [0.6600],
            "USD_JPY": [145.0000],
        }
        for index in range(1, count):
            factor = (0.00012 if index % 4 in (0, 1) else -0.00009) + (index % 7) * 0.000002
            residual = 0.00001 if index % 2 else -0.00001
            eur_usd_return = -(factor + residual)
            if index == 65:
                eur_usd_return -= 0.004
            prices["GBP_USD"].append(prices["GBP_USD"][-1] * math.exp(-factor))
            prices["AUD_USD"].append(prices["AUD_USD"][-1] * math.exp(-factor * 0.95))
            prices["USD_JPY"].append(prices["USD_JPY"][-1] * math.exp(factor * 1.05))
            prices["EUR_USD"].append(prices["EUR_USD"][-1] * math.exp(eur_usd_return))
        for index in range(66, count):
            if index < 72:
                prices["EUR_USD"][index] *= 1.0015
        campaign = self.campaign("eur_idiosyncratic_residual_reversion_v1.json")
        campaign["exact_specification"]["residual"]["trailing_regression_observations"] = 32
        result = evaluate_breadth(
            {
                instrument: {
                    "candles": candle_rows(values, instrument, self.start),
                    "spreads": spread_rows(count, self.start) if instrument == "EUR_USD" else [],
                }
                for instrument, values in prices.items()
            },
            campaign,
            approval_time_utc=iso(self.start + timedelta(minutes=15 * 55)),
            evaluated_at_utc=iso(self.start + timedelta(minutes=15 * 99)),
        )
        self.assertGreaterEqual(result["summaries"]["TREATMENT"]["priced_episode_count"], 1)
        event = next(
            value
            for value in result["records"]["TREATMENT"]
            if value["direction"] == "LONG"
        )
        self.assertGreater(
            datetime.fromisoformat(event["decision_time_utc"].replace("Z", "+00:00")),
            self.start + timedelta(minutes=15 * 55),
        )
        self.assertIn("rolling_beta", event)
        self.assertIn("eur_usd_direction_residual", event)


if __name__ == "__main__":
    unittest.main()
