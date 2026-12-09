import unittest

from fx_research_agent.family_markov_cme_v2 import context_tokens, latest_at_or_before


class FamilyMarkovCmeV2Test(unittest.TestCase):
    def test_latest_context_is_past_only(self):
        rows = [{"x": 1}, {"x": 2}]
        self.assertEqual(latest_at_or_before([1, 3], rows, 2), {"x": 1})
        self.assertIsNone(latest_at_or_before([1, 3], rows, 0))

    def test_tokens_are_structured_and_include_joint_context(self):
        row = {"v2_markov": {"direction_state": "UP", "volatility_state": "NORMAL", "volume_state": "HIGH"}, "v2_cme": {"direction": "UP", "range_ratio": "NORMAL", "volume_ratio": "HIGH", "close_location": "UPPER", "trend_60m": "UP", "roll_session": False}}
        tokens = context_tokens(row)
        self.assertIn("joint_direction=UP|UP", tokens)
        self.assertIn("cme_volume=HIGH", tokens)


if __name__ == "__main__":
    unittest.main()
