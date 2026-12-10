import unittest

from fx_research_agent.rising_price_impact_continuation import classify_sequence


class RisingPriceImpactContinuationTest(unittest.TestCase):
    def setUp(self):
        self.signal = {
            "sequence_bars": 3,
            "minimum_source_minutes_per_bar": 10,
            "minimum_volume_ratio_each_bar": 0.25,
            "maximum_volume_ratio_each_bar": 0.90,
            "maximum_sum_volume_ratio": 2.50,
            "minimum_cumulative_move_pips": 6.0,
            "minimum_final_to_first_impact_ratio": 1.50,
        }

    def test_classifies_same_direction_rising_impact(self):
        rows = [
            {"open": 1.1000, "close": 1.1001, "volume_ratio": 0.80, "source_minutes": 15, "roll_session": False},
            {"open": 1.1001, "close": 1.1003, "volume_ratio": 0.70, "source_minutes": 15, "roll_session": False},
            {"open": 1.1003, "close": 1.1007, "volume_ratio": 0.60, "source_minutes": 15, "roll_session": False},
        ]
        self.assertEqual(classify_sequence(rows, self.signal), 1)

    def test_rejects_non_thin_volume(self):
        rows = [
            {"open": 1.1000, "close": 1.1001, "volume_ratio": 0.80, "source_minutes": 15, "roll_session": False},
            {"open": 1.1001, "close": 1.1003, "volume_ratio": 0.95, "source_minutes": 15, "roll_session": False},
            {"open": 1.1003, "close": 1.1007, "volume_ratio": 0.60, "source_minutes": 15, "roll_session": False},
        ]
        self.assertIsNone(classify_sequence(rows, self.signal))


if __name__ == "__main__":
    unittest.main()
