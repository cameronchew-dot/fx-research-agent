import unittest
from datetime import date
from zoneinfo import ZoneInfo

from fx_research_agent.ecb_fix_inventory_reversal import local_boundary


class EcbFixInventoryReversalTest(unittest.TestCase):
    def test_local_boundary_respects_dst(self):
        zone = ZoneInfo("Europe/Brussels")
        winter = local_boundary(date(2024, 1, 10), "14:10", zone)
        summer = local_boundary(date(2024, 7, 10), "14:10", zone)
        self.assertEqual(winter.hour, 13)
        self.assertEqual(summer.hour, 12)


if __name__ == "__main__":
    unittest.main()
