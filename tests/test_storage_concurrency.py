import multiprocessing
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fx_research_agent.storage import connect, database_process_lock


def _hold_process_lock(db_path: str, ready) -> None:
    with database_process_lock(Path(db_path), timeout_seconds=2.0):
        ready.put(True)
        time.sleep(0.3)


class StorageConcurrencyTests(unittest.TestCase):
    def test_file_database_uses_wal_and_configured_busy_timeout(self):
        with tempfile.TemporaryDirectory() as temp:
            db = Path(temp) / "research.sqlite3"
            with patch.dict(
                os.environ,
                {"FX_RESEARCH_SQLITE_BUSY_TIMEOUT_SECONDS": "1.5"},
            ):
                with connect(db) as connection:
                    self.assertEqual(
                        connection.execute("PRAGMA journal_mode").fetchone()[0],
                        "wal",
                    )
                    self.assertEqual(
                        connection.execute("PRAGMA busy_timeout").fetchone()[0],
                        1500,
                    )

    def test_reconnect_does_not_rewrite_unchanged_schema_version(self):
        with tempfile.TemporaryDirectory() as temp:
            db = Path(temp) / "research.sqlite3"
            first = connect(db)
            first.close()
            connection = connect(db)
            try:
                self.assertEqual(connection.total_changes, 0)
            finally:
                connection.close()

    def test_process_lock_times_out_then_recovers(self):
        with tempfile.TemporaryDirectory() as temp:
            db = Path(temp) / "research.sqlite3"
            context = multiprocessing.get_context("spawn")
            ready = context.Queue()
            process = context.Process(
                target=_hold_process_lock,
                args=(str(db), ready),
            )
            process.start()
            self.assertTrue(ready.get(timeout=2.0))
            with self.assertRaisesRegex(TimeoutError, "research database lock"):
                with database_process_lock(
                    db,
                    timeout_seconds=0.05,
                    poll_seconds=0.01,
                ):
                    pass
            process.join(timeout=2.0)
            self.assertEqual(process.exitcode, 0)
            with database_process_lock(db, timeout_seconds=0.1) as metrics:
                self.assertEqual(metrics["lock_path"], f"{db}.lock")
                self.assertGreaterEqual(metrics["wait_seconds"], 0.0)


if __name__ == "__main__":
    unittest.main()
