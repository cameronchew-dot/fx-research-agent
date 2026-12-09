import unittest

from fx_research_agent.fred_release_calendar import group_release_dates


class FredReleaseCalendarTest(unittest.TestCase):
    def test_groups_simultaneous_releases_and_respects_dst(self):
        rows = [
            {"date": "2024-01-10", "release_id": 10, "release_name": "CPI"},
            {"date": "2024-01-10", "release_id": 50, "release_name": "Jobs"},
            {"date": "2024-07-10", "release_id": 10, "release_name": "CPI"},
        ]
        events = group_release_dates(
            rows, timezone_name="America/New_York", local_time="08:30"
        )
        self.assertEqual(events[0]["scheduled_at_utc"], "2024-01-10T13:30:00Z")
        self.assertEqual(events[0]["release_ids"], [10, 50])
        self.assertEqual(events[1]["scheduled_at_utc"], "2024-07-10T12:30:00Z")


if __name__ == "__main__":
    unittest.main()
