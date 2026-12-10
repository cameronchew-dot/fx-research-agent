from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import fcntl


SCHEMA_VERSION = "FX_RESEARCH_AGENT_DB_V12"
DEFAULT_SQLITE_BUSY_TIMEOUT_SECONDS = 300.0
DEFAULT_PROCESS_LOCK_TIMEOUT_SECONDS = 1800.0


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def payload_hash(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    timeout_seconds = float(
        os.getenv(
            "FX_RESEARCH_SQLITE_BUSY_TIMEOUT_SECONDS",
            str(DEFAULT_SQLITE_BUSY_TIMEOUT_SECONDS),
        )
    )
    connection = sqlite3.connect(db_path, timeout=timeout_seconds)
    connection.row_factory = sqlite3.Row
    connection.execute(f"PRAGMA busy_timeout={max(0, int(timeout_seconds * 1000))}")
    if str(db_path) != ":memory:":
        connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA synchronous=NORMAL")
    initialize(connection)
    return connection


@contextmanager
def database_process_lock(
    db_path: Path,
    *,
    timeout_seconds: float = DEFAULT_PROCESS_LOCK_TIMEOUT_SECONDS,
    poll_seconds: float = 0.25,
):
    """Serialize supervisor jobs that share the research SQLite database."""

    lock_path = Path(f"{db_path}.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    wait_started = time.monotonic()
    deadline = time.monotonic() + max(0.0, timeout_seconds)
    with lock_path.open("a+", encoding="utf-8") as handle:
        while True:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError(
                        f"timed out waiting for research database lock: {lock_path}"
                    )
                time.sleep(min(max(0.01, poll_seconds), remaining))
        try:
            yield {
                "lock_path": str(lock_path),
                "wait_seconds": round(time.monotonic() - wait_started, 6),
            }
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def initialize(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS metadata (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS hypotheses (
            hypothesis_id TEXT PRIMARY KEY,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            source_repo TEXT NOT NULL,
            source_commit TEXT NOT NULL,
            source_path TEXT NOT NULL,
            imported_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS hypothesis_events (
            event_id TEXT PRIMARY KEY,
            hypothesis_id TEXT NOT NULL,
            state TEXT NOT NULL,
            occurred_at_utc TEXT NOT NULL,
            actor TEXT NOT NULL,
            reason TEXT NOT NULL,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            FOREIGN KEY (hypothesis_id) REFERENCES hypotheses(hypothesis_id)
        );

        CREATE TABLE IF NOT EXISTS research_campaigns (
            campaign_id TEXT PRIMARY KEY,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS campaign_events (
            event_id TEXT PRIMARY KEY,
            campaign_id TEXT NOT NULL,
            state TEXT NOT NULL,
            occurred_at_utc TEXT NOT NULL,
            actor TEXT NOT NULL,
            reason TEXT NOT NULL,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            FOREIGN KEY (campaign_id) REFERENCES research_campaigns(campaign_id)
        );

        CREATE INDEX IF NOT EXISTS idx_campaign_events_campaign_time
            ON campaign_events(campaign_id, occurred_at_utc, event_id);

        CREATE TABLE IF NOT EXISTS experiment_specs (
            experiment_id TEXT PRIMARY KEY,
            hypothesis_id TEXT NOT NULL,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            predeclared_at_utc TEXT NOT NULL,
            FOREIGN KEY (hypothesis_id) REFERENCES hypotheses(hypothesis_id)
        );

        CREATE TABLE IF NOT EXISTS experiment_runs (
            run_id TEXT PRIMARY KEY,
            experiment_id TEXT NOT NULL,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            started_at_utc TEXT NOT NULL,
            FOREIGN KEY (experiment_id) REFERENCES experiment_specs(experiment_id)
        );

        CREATE TABLE IF NOT EXISTS experiment_controls (
            control_id TEXT PRIMARY KEY,
            experiment_id TEXT NOT NULL,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at_utc TEXT NOT NULL,
            FOREIGN KEY (experiment_id) REFERENCES experiment_specs(experiment_id)
        );

        CREATE TABLE IF NOT EXISTS findings (
            finding_id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            knowable_at_utc TEXT NOT NULL,
            FOREIGN KEY (run_id) REFERENCES experiment_runs(run_id)
        );

        CREATE TABLE IF NOT EXISTS market_data_manifests (
            manifest_id TEXT PRIMARY KEY,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            registered_at_utc TEXT NOT NULL,
            usable_for_testing INTEGER NOT NULL CHECK (usable_for_testing IN (0, 1))
        );

        CREATE TABLE IF NOT EXISTS evidence_manifests (
            manifest_id TEXT PRIMARY KEY,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            registered_at_utc TEXT NOT NULL,
            usable_for_testing INTEGER NOT NULL CHECK (usable_for_testing IN (0, 1))
        );

        CREATE TABLE IF NOT EXISTS autonomy_policies (
            policy_id TEXT PRIMARY KEY,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            registered_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS research_batches (
            batch_id TEXT PRIMARY KEY,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS batch_campaigns (
            membership_id TEXT PRIMARY KEY,
            batch_id TEXT NOT NULL,
            campaign_id TEXT NOT NULL,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            added_at_utc TEXT NOT NULL,
            UNIQUE(batch_id, campaign_id),
            FOREIGN KEY (batch_id) REFERENCES research_batches(batch_id),
            FOREIGN KEY (campaign_id) REFERENCES research_campaigns(campaign_id)
        );

        CREATE TABLE IF NOT EXISTS campaign_progress_snapshots (
            snapshot_id TEXT PRIMARY KEY,
            campaign_id TEXT NOT NULL,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            observed_at_utc TEXT NOT NULL,
            FOREIGN KEY (campaign_id) REFERENCES research_campaigns(campaign_id)
        );

        CREATE TABLE IF NOT EXISTS campaign_reviews (
            review_id TEXT PRIMARY KEY,
            campaign_id TEXT NOT NULL,
            run_id TEXT NOT NULL,
            decision TEXT NOT NULL,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            reviewed_at_utc TEXT NOT NULL,
            reviewed_by TEXT NOT NULL,
            FOREIGN KEY (campaign_id) REFERENCES research_campaigns(campaign_id),
            FOREIGN KEY (run_id) REFERENCES experiment_runs(run_id)
        );

        CREATE INDEX IF NOT EXISTS idx_campaign_reviews_campaign_time
            ON campaign_reviews(campaign_id, reviewed_at_utc, review_id);

        CREATE TABLE IF NOT EXISTS proposal_runs (
            proposal_run_id TEXT PRIMARY KEY,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS proposal_candidates (
            proposal_id TEXT PRIMARY KEY,
            proposal_run_id TEXT NOT NULL,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            filter_status TEXT NOT NULL,
            created_at_utc TEXT NOT NULL,
            FOREIGN KEY (proposal_run_id) REFERENCES proposal_runs(proposal_run_id)
        );

        CREATE TABLE IF NOT EXISTS downstream_exports (
            export_id TEXT PRIMARY KEY,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            approved_by TEXT NOT NULL,
            exported_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS research_notifications (
            notification_id TEXT PRIMARY KEY,
            event_type TEXT NOT NULL,
            subject_id TEXT NOT NULL,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            sent_at_utc TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_research_notifications_event_subject
            ON research_notifications(event_type, subject_id);

        CREATE TABLE IF NOT EXISTS motif_feature_artifacts (
            artifact_id TEXT PRIMARY KEY,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS motif_discovery_runs (
            run_id TEXT PRIMARY KEY,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS motif_predeclarations (
            predeclaration_id TEXT PRIMARY KEY,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS motif_evaluation_protocols (
            protocol_id TEXT PRIMARY KEY,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS motif_evaluation_runs (
            evaluation_run_id TEXT PRIMARY KEY,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS context_coverage_audits (
            audit_id TEXT PRIMARY KEY,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS context_feature_artifacts (
            artifact_id TEXT PRIMARY KEY,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS context_discovery_runs (
            run_id TEXT PRIMARY KEY,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS context_predeclarations (
            predeclaration_id TEXT PRIMARY KEY,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS context_evaluation_protocols (
            protocol_id TEXT PRIMARY KEY,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS context_evaluation_runs (
            evaluation_run_id TEXT PRIMARY KEY,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS external_result_manifests (
            package_id TEXT PRIMARY KEY,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            imported_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS external_research_results (
            result_id TEXT PRIMARY KEY,
            payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            package_id TEXT NOT NULL,
            hypothesis_id TEXT NOT NULL,
            instrument TEXT NOT NULL,
            result_status TEXT NOT NULL,
            knowable_at_utc TEXT NOT NULL,
            imported_at_utc TEXT NOT NULL,
            FOREIGN KEY (package_id) REFERENCES external_result_manifests(package_id)
        );

        CREATE INDEX IF NOT EXISTS idx_external_results_hypothesis
            ON external_research_results(hypothesis_id, knowable_at_utc, result_id);
        """
    )
    schema_row = connection.execute(
        "SELECT value FROM metadata WHERE key='schema_version'"
    ).fetchone()
    if schema_row is None:
        connection.execute(
            "INSERT INTO metadata(key, value) VALUES('schema_version', ?)",
            (SCHEMA_VERSION,),
        )
    elif schema_row["value"] != SCHEMA_VERSION:
        connection.execute(
            "UPDATE metadata SET value=? WHERE key='schema_version'",
            (SCHEMA_VERSION,),
        )
    connection.commit()


def insert_immutable(
    connection: sqlite3.Connection,
    table: str,
    id_column: str,
    record_id: str,
    payload: dict[str, Any],
    extra_columns: dict[str, Any],
) -> bool:
    caller_manages_transaction = bool(getattr(connection, "in_transaction", False))
    digest = payload_hash(payload)
    existing = connection.execute(
        f"SELECT payload_hash FROM {table} WHERE {id_column} = ?", (record_id,)
    ).fetchone()
    if existing:
        if existing["payload_hash"] != digest:
            raise ValueError(f"conflicting immutable rewrite for {table}:{record_id}")
        return False

    columns = [id_column, "payload_hash", "payload_json", *extra_columns.keys()]
    values = [record_id, digest, canonical_json(payload), *extra_columns.values()]
    placeholders = ", ".join("?" for _ in columns)
    try:
        connection.execute(
            f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})",
            values,
        )
    except sqlite3.IntegrityError:
        # A concurrent scheduler may insert the same immutable record after the
        # preflight read. Re-read it and preserve the normal idempotent/conflict
        # semantics instead of treating the harmless race as an ingest failure.
        raced = connection.execute(
            f"SELECT payload_hash FROM {table} WHERE {id_column} = ?",
            (record_id,),
        ).fetchone()
        if raced is None:
            raise
        if raced["payload_hash"] != digest:
            raise ValueError(
                f"conflicting immutable rewrite for {table}:{record_id}"
            )
        return False
    if not caller_manages_transaction:
        connection.commit()
    return True

