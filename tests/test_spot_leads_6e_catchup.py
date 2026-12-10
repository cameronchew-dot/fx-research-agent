import unittest

from fx_research_agent.spot_leads_6e_catchup import qualifies_feature


class SpotLeadsSixECatchupTest(unittest.TestCase):
    def setUp(self):
        self.signal = {
            "absolute_residual_pct_minimum": 0.03,
            "robust_z_minimum_absolute": 2.5,
            "absolute_spot_return_pct_minimum": 0.02,
            "minimum_6e_volume_ratio": 0.25,
            "maximum_6e_volume_ratio": 0.90,
        }

    def test_positive_spot_lead_maps_to_long_futures(self):
        feature = {
            "residual_pct": 0.05,
            "residual_robust_z": 3.0,
            "spot_return_pct": 0.07,
            "futures_volume_ratio": 0.70,
        }
        self.assertEqual(qualifies_feature(feature, self.signal), 1)

    def test_rejects_when_spot_does_not_agree_with_residual(self):
        feature = {
            "residual_pct": 0.05,
            "residual_robust_z": 3.0,
            "spot_return_pct": -0.07,
            "futures_volume_ratio": 0.70,
        }
        self.assertIsNone(qualifies_feature(feature, self.signal))


if __name__ == "__main__":
    unittest.main()
