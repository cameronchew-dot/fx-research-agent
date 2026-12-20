import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fx_research_agent.databento_monitor import (
    build_refresh_monitor,
    notify_refresh_monitor,
    provider_available_end,
)
from fx_research_agent.storage import connect


class FakeMetadata:
    def get_dataset_range(self, **_kwargs):
        return {"start": "2010-06-06T00:00:00Z", "end": "2026-12-20T18:37:00Z"}


class FakeClient:
    metadata = FakeMetadata()


class DatabentoMonitorTests(unittest.TestCase):
    def test_provider_end_is_floored_to_completed_hour(self):
        self.assertEqual(provider_available_end(FakeClient()), "2026-12-20T18:00:00Z")

    @patch("fx_research_agent.databento_monitor.build_refresh_plan")
    def test_monitor_is_price_only_and_sums_required_jobs(self, build_plan):
        build_plan.side_effect = [
            {
                "product": product,
                "required_job_count": count,
                "estimated_total_cost_usd": cost,
            }
            for product, count, cost in (
                ("6E", 3, 0.31),
                ("6J", 0, 0.00),
                ("6A", 3, 0.22),
            )
        ]
        report = build_refresh_monitor(
            FakeClient(),
            Path("packages"),
            requested_end_utc="2026-12-20T18:00:00Z",
            checked_at_utc="2026-12-20T19:00:00Z",
        )
        self.assertEqual(report["status"], "REFRESH_AVAILABLE")
        self.assertEqual(report["required_job_count"], 6)
        self.assertEqual(report["estimated_total_cost_usd"], 0.53)
        self.assertTrue(report["authority"]["manual_submission_only"])
        self.assertFalse(report["authority"]["automatic_spending"])

    def test_refresh_notification_is_quiet_when_current_and_deduplicated(self):
        with tempfile.TemporaryDirectory() as directory:
            connection = connect(Path(directory) / "research.sqlite3")
            messages = []
            current = notify_refresh_monitor(connection, {"status": "CURRENT"})
            report = {
                "status": "REFRESH_AVAILABLE",
                "requested_end_utc": "2026-12-20T18:00:00Z",
                "required_job_count": 3,
                "estimated_total_cost_usd": 0.25,
                "products": [{"product": "6E", "required_job_count": 3}],
            }
            with patch.dict(
                "os.environ", {"FX_RESEARCH_DISCORD_WEBHOOK_URL": "test"}
            ):
                with patch(
                    "fx_research_agent.notifications._discord_transport",
                    lambda _url, message: messages.append(message),
                ):
                    first = notify_refresh_monitor(connection, report)
                    second = notify_refresh_monitor(connection, report)
            connection.close()
        self.assertEqual(current["status"], "QUIET_NO_REFRESH_REQUIRED")
        self.assertEqual(first["status"], "SENT")
        self.assertEqual(second["status"], "ALREADY_SENT")
        self.assertIn("No purchase made", messages[0])


if __name__ == "__main__":
    unittest.main()
