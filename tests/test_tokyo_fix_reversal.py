import unittest
from datetime import date
from zoneinfo import ZoneInfo

from fx_research_agent.tokyo_fix_reversal import local_boundary


class TokyoFixReversalTest(unittest.TestCase):
    def test_tokyo_boundary_has_no_dst_shift(self):
        zone = ZoneInfo("Asia/Tokyo")
        winter = local_boundary(date(2024, 1, 10), "09:55", zone)
        summer = local_boundary(date(2024, 7, 10), "09:55", zone)
        self.assertEqual((winter.hour, winter.minute), (0, 55))
        self.assertEqual((summer.hour, summer.minute), (0, 55))


if __name__ == "__main__":
    unittest.main()
