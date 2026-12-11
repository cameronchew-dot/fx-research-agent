import json
import unittest
from pathlib import Path

from fx_research_agent.campaigns import validate_campaign
from fx_research_agent.market_mechanism_forward import (
    EUR_IDIOSYNCRATIC_RESIDUAL_SOURCE,
    MARKET_MECHANISM_SOURCES,
)


ROOT = Path(__file__).resolve().parents[1]
CAMPAIGN_NAMES = (
    "eur_cme_volume_node_migration_v1.json",
    "eur_cme_price_open_interest_state_v1.json",
    "eur_imm_roll_spot_basis_v1.json",
    "eur_cme_session_handoff_flow_v1.json",
    "eur_idiosyncratic_residual_reversion_v1.json",
    "eur_macro_shock_assimilation_v1.json",
)


class SixMechanismCampaignBundleTests(unittest.TestCase):
    def load(self, name):
        return json.loads((ROOT / "config" / "campaigns" / name).read_text())

    def test_all_campaigns_are_valid_inert_drafts(self):
        for name in CAMPAIGN_NAMES:
            with self.subTest(name=name):
                campaign = self.load(name)
                validate_campaign(campaign)
                self.assertEqual(campaign["state"], "DRAFT")
                self.assertTrue(all(value is False for value in campaign["authority"].values()))
                self.assertFalse(campaign["multiple_comparisons_policy"]["parameter_sweeps_allowed"])

    def test_unavailable_sources_refuse_convenient_proxies(self):
        volume = self.load("eur_cme_volume_node_migration_v1.json")
        handoff = self.load("eur_cme_session_handoff_flow_v1.json")
        basis = self.load("eur_imm_roll_spot_basis_v1.json")
        macro = self.load("eur_macro_shock_assimilation_v1.json")
        self.assertIn("CME_FX_TRADE_AT_PRICE_PROFILE", volume["required_data_classes"])
        self.assertTrue(volume["stopping_rules"]["missing_trade_at_price_data_blocks_evaluation"])
        self.assertIn("CME_FX_AGGRESSOR_IMBALANCE", handoff["required_data_classes"])
        self.assertTrue(handoff["stopping_rules"]["no_candle_sign_flow_proxy"])
        self.assertIn("CME_SPOT_BASIS", basis["required_data_classes"])
        self.assertTrue(basis["stopping_rules"]["no_proxy_basis_substitution"])
        self.assertIn("MACRO_CONSENSUS_SURPRISES", macro["required_data_classes"])
        self.assertTrue(macro["stopping_rules"]["timestamped_consensus_required"])

    def test_residual_lane_is_the_only_new_runtime_evaluator(self):
        residual = self.load("eur_idiosyncratic_residual_reversion_v1.json")
        self.assertEqual(residual["population"]["source"], EUR_IDIOSYNCRATIC_RESIDUAL_SOURCE)
        self.assertIn(EUR_IDIOSYNCRATIC_RESIDUAL_SOURCE, MARKET_MECHANISM_SOURCES)
        for name in set(CAMPAIGN_NAMES) - {"eur_idiosyncratic_residual_reversion_v1.json"}:
            source = self.load(name)["population"]["source"]
            self.assertNotIn(source, MARKET_MECHANISM_SOURCES)


if __name__ == "__main__":
    unittest.main()
