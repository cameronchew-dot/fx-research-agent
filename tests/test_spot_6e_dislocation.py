import unittest

from fx_research_agent.bond_spread_catchup import robust_z


class Spot6eDislocationTest(unittest.TestCase):
    def test_positive_outlier_has_positive_robust_z(self):
        history = [-0.01, -0.005, 0.0, 0.005, 0.01]
        self.assertGreater(robust_z(0.05, history), 2.5)

    def test_negative_outlier_has_negative_robust_z(self):
        history = [-0.01, -0.005, 0.0, 0.005, 0.01]
        self.assertLess(robust_z(-0.05, history), -2.5)


if __name__ == "__main__":
    unittest.main()
