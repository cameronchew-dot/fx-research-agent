import unittest

from fx_research_agent.family_garch_cme_htf_v1 import context_tokens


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


if __name__ == "__main__":
    unittest.main()
