import json
import unittest
from pathlib import Path

from fx_research_agent.campaigns import load_campaign


class CmeBearishOiForwardCampaignTests(unittest.TestCase):
    def test_campaign_is_forward_only_inert_and_cost_locked(self) -> None:
        campaign = load_campaign(Path("config/campaigns/eur_cme_bearish_price_oi_build_forward_v2.json"))
        population = campaign["population"]
        self.assertEqual(population["historical_discovery_rows_permitted"], 0)
        self.assertEqual(population["sealed_v1_rows_permitted"], 0)
        self.assertTrue(campaign["stopping_rules"]["new_data_after_frozen_at_required"])
        self.assertEqual(campaign["exact_specification"]["direction"], "SHORT")
        self.assertEqual(campaign["exact_specification"]["cost_model"]["round_trip_price_cost"], 0.00014)
        self.assertFalse(campaign["authority"]["automatic_approval"])
        self.assertFalse(campaign["authority"]["order_authority"])

    def test_genesis_contains_distinct_forward_hypothesis(self) -> None:
        registry = json.loads(Path("config/genesis_hypotheses.json").read_text(encoding="utf-8"))
        hypotheses = {row["hypothesis_id"]: row for row in registry["hypotheses"]}
        hypothesis = hypotheses["HYP_EUR_CME_BEARISH_PRICE_OI_BUILD_FORWARD_V2"]
        self.assertIn("none of the discovery", hypothesis["overlap_notes"].lower())
        self.assertEqual(hypothesis["state"], "PROPOSED")


if __name__ == "__main__":
    unittest.main()
