import unittest
from datetime import date

from fx_research_agent.japan_holiday_calendar import (
    is_bank_business_day,
    parse_cabinet_holidays,
)


class JapanHolidayCalendarTest(unittest.TestCase):
    def test_cp932_calendar_and_bank_closures(self):
        payload = "日付,名称\r\n2024/1/1,元日\r\n".encode("cp932")
        rows = parse_cabinet_holidays(payload)
        self.assertEqual(rows, [{"date": "2024-01-01", "name": "元日"}])
        holidays = {"2024-01-01"}
        self.assertFalse(is_bank_business_day(date(2024, 1, 1), holidays))
        self.assertFalse(is_bank_business_day(date(2024, 1, 2), holidays))
        self.assertTrue(is_bank_business_day(date(2024, 1, 4), holidays))


if __name__ == "__main__":
    unittest.main()
