import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fx_research_agent.databento_continuous import PackageRef
from fx_research_agent.databento_incremental import (
    build_refresh_plan,
    submit_refresh_plan,
    write_receipt,
)


class FakeMetadata:
    def __init__(self) -> None:
        self.calls = []

    def get_cost(self, **kwargs):
        self.calls.append(kwargs)
        return {"ohlcv-1m": 1.25, "statistics": 0.15, "definition": 0.10}[kwargs["schema"]]


class FakeBatch:
    def __init__(self) -> None:
        self.calls = []

    def submit_job(self, **kwargs):
        self.calls.append(kwargs)
        return {"id": f"JOB-{kwargs['schema']}"}


class FakeClient:
    def __init__(self) -> None:
        self.metadata = FakeMetadata()
        self.batch = FakeBatch()


def reference(category: str, schema: str) -> PackageRef:
    return PackageRef(
        product="6E",
        source_schema=schema,
        package_dir=Path("."),
        payload_path=Path("payload.json"),
        manifest_path=Path("manifest.json"),
        payload={"source_job_id": f"OLD-{category}"},
        manifest={
            "manifest_id": f"OLD-{category}",
            "window_start_utc": "2010-06-06T00:00:00Z",
            "window_end_utc": "2026-11-06T00:00:00Z",
        },
    )


PACKAGES = {
    "bars": [reference("bars", "ohlcv-1m")],
    "statistics": [reference("statistics", "statistics")],
    "definition": [reference("definition", "definition")],
}


class DatabentoIncrementalTests(unittest.TestCase):
    @patch("fx_research_agent.databento_incremental.discover_packages", return_value=PACKAGES)
    def test_unpriced_plan_has_no_provider_side_effect(self, _discover) -> None:
        plan = build_refresh_plan(Path("packages"), "6E", "2026-12-01T00:00:00Z")
        self.assertEqual(plan["required_job_count"], 3)
        self.assertEqual(plan["cost_status"], "API_KEY_REQUIRED")
        self.assertIsNone(plan["estimated_total_cost_usd"])

    @patch("fx_research_agent.databento_incremental.discover_packages", return_value=PACKAGES)
    def test_priced_plan_and_capped_submission(self, _discover) -> None:
        client = FakeClient()
        plan = build_refresh_plan(
            Path("packages"), "6E", "2026-12-01T00:00:00Z", client=client
        )
        self.assertAlmostEqual(plan["estimated_total_cost_usd"], 1.50)
        with self.assertRaisesRegex(ValueError, "exceeds explicit cap"):
            submit_refresh_plan(client, plan, max_total_cost_usd=1.49)
        self.assertEqual(client.batch.calls, [])
        receipt = submit_refresh_plan(client, plan, max_total_cost_usd=1.50)
        self.assertEqual(len(receipt["submitted_jobs"]), 3)
        self.assertTrue(all(call["stype_in"] == "parent" for call in client.batch.calls))
        self.assertTrue(all(call["map_symbols"] is False for call in client.batch.calls))

    def test_receipt_is_immutable_and_idempotent(self) -> None:
        receipt = {"status": "SUBMITTED", "submitted_jobs": [{"id": "ONE"}]}
        with tempfile.TemporaryDirectory() as directory:
            first = write_receipt(receipt, Path(directory))
            second = write_receipt(receipt, Path(directory))
            self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
