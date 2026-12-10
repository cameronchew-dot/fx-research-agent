import unittest

from fx_research_agent.falling_price_impact_reversal import classify_sequence


class FallingPriceImpactReversalTest(unittest.TestCase):
    def setUp(self):
        self.signal = {
            "sequence_bars": 3,
            "minimum_source_minutes_per_bar": 10,
            "minimum_volume_ratio_each_bar": 1.0,
            "minimum_sum_volume_ratio": 3.75,
            "minimum_cumulative_move_pips": 6.0,
            "maximum_final_to_first_impact_ratio": 0.60,
        }

    def test_classifies_same_direction_falling_impact(self):
        rows = [
            {"open": 1.1000, "close": 1.1004, "volume_ratio": 1.25, "source_minutes": 15, "roll_session": False},
            {"open": 1.1004, "close": 1.1007, "volume_ratio": 1.25, "source_minutes": 15, "roll_session": False},
            {"open": 1.1007, "close": 1.1009, "volume_ratio": 1.25, "source_minutes": 15, "roll_session": False},
        ]
        self.assertEqual(classify_sequence(rows, self.signal), 1)

    def test_rejects_mixed_direction(self):
        rows = [
            {"open": 1.1000, "close": 1.1004, "volume_ratio": 1.25, "source_minutes": 15, "roll_session": False},
            {"open": 1.1004, "close": 1.1002, "volume_ratio": 1.25, "source_minutes": 15, "roll_session": False},
            {"open": 1.1002, "close": 1.1004, "volume_ratio": 1.25, "source_minutes": 15, "roll_session": False},
        ]
        self.assertIsNone(classify_sequence(rows, self.signal))


if __name__ == "__main__":
    unittest.main()
