#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fx_research_agent.market_data import (  # noqa: E402
    market_data_status,
    register_manifest,
    sync_market_exports,
)
from fx_research_agent.evidence import (  # noqa: E402
    evidence_status,
    register_manifest as register_evidence_manifest,
    sync_evidence_exports,
)
from fx_research_agent.campaigns import (  # noqa: E402
    approve_campaign,
    campaign_data_readiness,
    campaign_report,
    park_campaign,
    register_campaign,
)
from fx_research_agent.experiments import experiment_report, run_campaign  # noqa: E402
from fx_research_agent.campaign_reviews import review_campaign  # noqa: E402
from fx_research_agent.automation import (  # noqa: E402
    automation_status,
    refresh_approved_campaigns,
    register_policy,
)
from fx_research_agent.batches import add_campaign_to_batch, batch_report, register_batch  # noqa: E402
from fx_research_agent.proposals import (  # noqa: E402
    load_local_env,
    proposal_status,
    run_proposal_cycle,
)
from fx_research_agent.registry import backlog, import_genesis, review_hypothesis, status  # noqa: E402
from fx_research_agent.storage import connect, database_process_lock  # noqa: E402
from fx_research_agent.notifications import (  # noqa: E402
    notification_status,
    notify_gate_crossings,
    notify_new_campaign_episodes,
    notify_ingest_failures,
    notify_proposals_for_review,
)
from fx_research_agent.literature_panels import panel_status  # noqa: E402
from fx_research_agent.financing_sources import audit_paths  # noqa: E402
from fx_research_agent.motif_discovery import (  # noqa: E402
    build_feature_matrix,
    motif_status,
    register_predeclaration,
    run_discovery,
)
from fx_research_agent.motif_evaluation import (  # noqa: E402
    evaluate_development,
    register_evaluation_protocol,
)
from fx_research_agent.context_discovery import (  # noqa: E402
    audit_context_coverage,
    build_context_feature_matrix,
    context_discovery_status,
    run_context_discovery,
)
from fx_research_agent.context_evaluation import (  # noqa: E402
    evaluate_development as evaluate_context_development,
    export_context_labels,
    register_evaluation_protocol as register_context_evaluation_protocol,
    register_predeclaration as register_context_predeclaration,
)
from fx_research_agent.result_packages import (  # noqa: E402
    pair_research_inventory,
    result_status,
    sync_packages,
)
from fx_research_agent.portfolio import build_portfolio_opportunity_report  # noqa: E402
from fx_research_agent.futures_context import futures_context_status  # noqa: E402
from fx_research_agent.edge_forensics import (  # noqa: E402
    build_cross_system_edge_forensics,
)
from fx_research_agent.signal_context_forensics import (  # noqa: E402
    build_signal_context_forensics,
)
from fx_research_agent.regime_enrichment import build_regime_enrichment  # noqa: E402
from fx_research_agent.exit_management_research import (  # noqa: E402
    build_exit_management_report,
)
from fx_research_agent.strategy_coverage import build_strategy_coverage  # noqa: E402
from fx_research_agent.family_meta_label import run_study as run_family_meta_label_study  # noqa: E402
from fx_research_agent.family_context_v2_coverage import build_coverage_report as build_family_context_v2_coverage  # noqa: E402
from fx_research_agent.family_markov_cme_v2 import run_study as run_family_markov_cme_v2  # noqa: E402
from fx_research_agent.family_garch_cme_htf_v1 import run_study as run_family_garch_cme_htf_v1  # noqa: E402
from fx_research_agent.london_fix_inventory_reversal import run_study as run_london_fix_inventory_reversal  # noqa: E402
from fx_research_agent.cme_absorption_reversal import run_study as run_cme_absorption_reversal  # noqa: E402
from fx_research_agent.bond_spread_catchup import (  # noqa: E402
    run_study as run_bond_spread_catchup,
    run_v2_validation as run_bond_spread_catchup_v2,
)
from fx_research_agent.spot_6e_dislocation import run_study as run_spot_6e_dislocation  # noqa: E402
from fx_research_agent.ecb_fix_inventory_reversal import run_study as run_ecb_fix_inventory_reversal  # noqa: E402
from fx_research_agent.post_news_rates_fx_disagreement import run_study as run_post_news_rates_fx_disagreement  # noqa: E402
from fx_research_agent.tokyo_fix_reversal import run_study as run_tokyo_fix_reversal  # noqa: E402
from fx_research_agent.falling_price_impact_reversal import run_study as run_falling_price_impact_reversal  # noqa: E402
from fx_research_agent.rising_price_impact_continuation import run_study as run_rising_price_impact_continuation  # noqa: E402
from fx_research_agent.spot_leads_6e_catchup import run_study as run_spot_leads_6e_catchup  # noqa: E402


DEFAULT_DB = ROOT / "data" / "fx_research_agent.sqlite3"
DEFAULT_GENESIS = ROOT / "config" / "genesis_hypotheses.json"


def sibling_repo_root(name: str, *, runtime_root: Path | None = None) -> Path:
    base = runtime_root or Path(
        os.getenv("FX_RESEARCH_RUNTIME_ROOT", str(ROOT.parent))
    )
    override = os.getenv(f"FX_RESEARCH_{name.upper()}_ROOT")
    return Path(override) if override else base / name


EUR_BOT_ROOT = sibling_repo_root("eur_bot")
EUR_AGENT_ROOT = sibling_repo_root("eur_agent")
DEFAULT_MARKET_SOURCE = EUR_BOT_ROOT / "exports" / "fx_research"
DEFAULT_MARKET_INBOX = ROOT / "data" / "inbox"
DEFAULT_MARKET_SYNC_STATUS = ROOT / "data" / "market_ingest_status.json"
DEFAULT_MARKET_DATA_STATUS = ROOT / "data" / "market_data_status.json"
DEFAULT_EVIDENCE_SOURCE = EUR_AGENT_ROOT / "exports" / "fx_research"
DEFAULT_EVIDENCE_INBOX = ROOT / "data" / "evidence_inbox"
DEFAULT_EVIDENCE_SYNC_STATUS = ROOT / "data" / "evidence_ingest_status.json"
DEFAULT_EVIDENCE_STATUS = ROOT / "data" / "research_evidence_status.json"
DEFAULT_CAMPAIGN = ROOT / "config" / "campaigns" / "eur_trend_location_range_forward_v1.json"
DEFAULT_CAMPAIGN_STATUS = ROOT / "data" / "campaign_status.json"
DEFAULT_AUTONOMY_POLICY = ROOT / "config" / "autonomy_policy.json"
DEFAULT_BATCH = ROOT / "config" / "batches" / "eur_forward_batch_v1.json"
DEFAULT_AUTOMATION_STATUS = ROOT / "data" / "automation_status.json"
DEFAULT_SUPERVISOR_RUNTIME_STATUS = ROOT / "data" / "supervisor_runtime_status.json"
DEFAULT_PROPOSAL_STATUS = ROOT / "data" / "proposal_status.json"
DEFAULT_FINANCING_SOURCE_CATALOG = ROOT / "config" / "g10_financing_source_catalog.json"
DEFAULT_LITERATURE_PANEL_CONTRACT = ROOT / "config" / "g10_literature_panel_contract.json"
DEFAULT_MOTIF_CONTRACT = ROOT / "config" / "fx_motif_discovery_v1.json"
DEFAULT_MOTIF_PREDECLARATION = ROOT / "config" / "fx_motif_predeclaration_v1.json"
DEFAULT_MOTIF_EVALUATION_PROTOCOL = ROOT / "config" / "fx_motif_evaluation_protocol_v1.json"
DEFAULT_MOTIF_DIR = ROOT / "data" / "motif_discovery"
DEFAULT_CONTEXT_CONTRACT = ROOT / "config" / "fx_context_discovery_v1.json"
DEFAULT_CONTEXT_COVERAGE_STATUS = ROOT / "data" / "context_coverage_status.json"
DEFAULT_CONTEXT_DIR = ROOT / "data" / "context_discovery"
DEFAULT_CONTEXT_PREDECLARATION = ROOT / "config" / "fx_context_predeclaration_v1.json"
DEFAULT_CONTEXT_EVALUATION_PROTOCOL = ROOT / "config" / "fx_context_evaluation_protocol_v1.json"
DEFAULT_CONTEXT_LABEL_EXPORT = ROOT / "data" / "context_discovery" / "context_labels_v1.json"
DEFAULT_RESULT_SOURCE = EUR_BOT_ROOT / "exports" / "fx_research_results"
DEFAULT_RESULT_INBOX = ROOT / "data" / "result_inbox"
DEFAULT_RESULT_STATUS = ROOT / "data" / "research_result_status.json"
DEFAULT_PAIR_RESEARCH_INVENTORY = ROOT / "data" / "pair_research_inventory.json"
DEFAULT_EDGE_FORENSICS = ROOT / "data" / "cross_system_edge_forensics.json"
DEFAULT_SIGNAL_CONTEXT_FORENSICS = ROOT / "data" / "signal_context_forensics.json"
DEFAULT_SIGNAL_REGIME_ENRICHMENT = ROOT / "data" / "signal_regime_enrichment.json"
DEFAULT_EXIT_MANAGEMENT_CONTRACT = ROOT / "config" / "exit_management_research_v1.json"
DEFAULT_EXIT_MANAGEMENT_REPORT = ROOT / "data" / "exit_management_research.json"
DEFAULT_EUR_AGENT_DB = EUR_AGENT_ROOT / "data" / "eur_agent.sqlite3"
DEFAULT_EUR_AGENT_EXPERIMENT = (
    EUR_AGENT_ROOT / "config" / "agent_experiment_contract.json"
)
DEFAULT_EUR_PROFILE_VALIDATION = EUR_BOT_ROOT / "data" / "eur_profile_validation.json"
DEFAULT_EUR_PROFILE_DATED = (
    EUR_BOT_ROOT / "data" / "eur_active_profile_dated_confirmation.json"
)
DEFAULT_PORTFOLIO_STATUS = ROOT / "data" / "portfolio_opportunity_report.json"
DEFAULT_CME_CONTEXT_CONTRACT = ROOT / "config" / "cme_fx_context_contract.json"
DEFAULT_STRATEGY_COVERAGE_CONTRACT = ROOT / "config" / "strategy_coverage_contract.json"
DEFAULT_STRATEGY_COVERAGE = ROOT / "data" / "strategy_coverage.json"
DEFAULT_FAMILY_META_LABEL_CONTRACT = ROOT / "config" / "universal_family_meta_label_v1.json"
DEFAULT_FAMILY_META_LABEL_MANIFEST = (
    EUR_BOT_ROOT / "exports" / "fx_research" / "eur_family_meta_label_v1" / "manifest.json"
)
DEFAULT_FAMILY_META_LABEL_REPORT = ROOT / "data" / "universal_family_meta_label_v1.json"
DEFAULT_FAMILY_CONTEXT_V2_EXPORT = EUR_BOT_ROOT / "exports" / "fx_research" / "eur_family_context_v2_coverage.json"
DEFAULT_FAMILY_CONTEXT_V2_CONTRACT = ROOT / "config" / "universal_family_context_v2_coverage.json"
DEFAULT_FAMILY_CONTEXT_V2_REPORT = ROOT / "data" / "universal_family_context_v2_coverage.json"
DEFAULT_CME_6E_CONTINUOUS_MANIFEST = ROOT / "data" / "derived" / "databento_continuous" / "6E" / "B4E29C6EA1D8FC3D4AA7" / "6e.causal-continuous.market.manifest.json"
DEFAULT_FAMILY_CONTEXT_V2_FEATURE_MANIFEST = EUR_BOT_ROOT / "exports" / "fx_research" / "eur_family_context_v2_features" / "manifest.json"
DEFAULT_FAMILY_MARKOV_CME_V2_CONTRACT = ROOT / "config" / "universal_family_markov_cme_v2.json"
DEFAULT_FAMILY_MARKOV_CME_V2_REPORT = ROOT / "data" / "universal_family_markov_cme_v2.json"
DEFAULT_FAMILY_GARCH_CME_HTF_CONTRACT = ROOT / "config" / "universal_family_garch_cme_htf_v1_1.json"
DEFAULT_FAMILY_GARCH_CME_HTF_REPORT = ROOT / "data" / "universal_family_garch_cme_htf_v1_1.json"
DEFAULT_LONDON_FIX_SPOT_MANIFEST = EUR_BOT_ROOT / "exports" / "fx_research" / "eur_london_fix_m5" / "manifest.json"
DEFAULT_LONDON_FIX_CONTRACT = ROOT / "config" / "eur_daily_london_fix_inventory_reversal_v1.json"
DEFAULT_LONDON_FIX_REPORT = ROOT / "data" / "eur_daily_london_fix_inventory_reversal_v1.json"
DEFAULT_CME_ABSORPTION_CONTRACT = ROOT / "config" / "eur_6e_absorption_prior_day_reversal_v1.json"
DEFAULT_CME_ABSORPTION_REPORT = ROOT / "data" / "eur_6e_absorption_prior_day_reversal_v1.json"
DEFAULT_BOND_CATCHUP_SPOT_MANIFEST = EUR_BOT_ROOT / "exports" / "fx_research" / "EUR_USD_HISTORICAL_CANDLES_20261002T200000_b5ba08d52d34.manifest.json"
DEFAULT_BOND_CATCHUP_GERMANY_MANIFEST = EUR_BOT_ROOT / "exports" / "fx_research" / "DE10YB_EUR_HISTORICAL_CANDLES_20261002T190000_40b5d09bd019.manifest.json"
DEFAULT_BOND_CATCHUP_US_MANIFEST = EUR_BOT_ROOT / "exports" / "fx_research" / "USB10Y_USD_HISTORICAL_CANDLES_20261002T200000_363ee2c0f861.manifest.json"
DEFAULT_BOND_CATCHUP_CONTRACT = ROOT / "config" / "eur_bond_spread_catchup_v1.json"
DEFAULT_BOND_CATCHUP_REPORT = ROOT / "data" / "eur_bond_spread_catchup_v1.json"
DEFAULT_BOND_CATCHUP_V2_CONTRACT = ROOT / "config" / "eur_bond_spread_catchup_v2.json"
DEFAULT_TAIL_RISK_V2_POLICY = ROOT / "config" / "universal_tail_risk_gate_v2.json"
DEFAULT_BOND_CATCHUP_V2_REPORT = ROOT / "data" / "eur_bond_spread_catchup_v2.json"
DEFAULT_SPOT_6E_DISLOCATION_CONTRACT = ROOT / "config" / "eur_spot_6e_dislocation_repair_v1.json"
DEFAULT_SPOT_6E_DISLOCATION_REPORT = ROOT / "data" / "eur_spot_6e_dislocation_repair_v1.json"
DEFAULT_ECB_FIX_CONTRACT = ROOT / "config" / "eur_ecb_fix_inventory_reversal_v1.json"
DEFAULT_ECB_FIX_REPORT = ROOT / "data" / "eur_ecb_fix_inventory_reversal_v1.json"
DEFAULT_POST_NEWS_CONTRACT = ROOT / "config" / "eur_post_news_rates_fx_disagreement_v1.json"
DEFAULT_POST_NEWS_CALENDAR_MANIFEST = ROOT / "data" / "external" / "fred_us_releases_v1" / "manifest.json"
DEFAULT_POST_NEWS_REPORT = ROOT / "data" / "eur_post_news_rates_fx_disagreement_v1.json"
DEFAULT_USDJPY_SPOT_MANIFEST = EUR_BOT_ROOT / "exports" / "fx_research" / "USD_JPY_HISTORICAL_CANDLES_20261029T170000_d51de63297f5.manifest.json"
DEFAULT_CME_6J_CONTINUOUS_MANIFEST = ROOT / "data" / "derived" / "databento_continuous" / "6J" / "EC7B572F0FADDCE3ADA3" / "6j.causal-continuous.market.manifest.json"
DEFAULT_JAPAN_HOLIDAY_MANIFEST = ROOT / "data" / "external" / "japan_bank_holidays_v1" / "manifest.json"
DEFAULT_TOKYO_FIX_CONTRACT = ROOT / "config" / "usdjpy_tokyo_fix_reversal_v1.json"
DEFAULT_TOKYO_FIX_REPORT = ROOT / "data" / "usdjpy_tokyo_fix_reversal_v1.json"
DEFAULT_EUR_M15_HISTORICAL_MANIFEST = EUR_BOT_ROOT / "exports" / "fx_research" / "EUR_USD_HISTORICAL_CANDLES_20261002T204500_5a7afd586133.manifest.json"
DEFAULT_FALLING_IMPACT_CONTRACT = ROOT / "config" / "eur_6e_falling_price_impact_reversal_v1.json"
DEFAULT_FALLING_IMPACT_REPORT = ROOT / "data" / "eur_6e_falling_price_impact_reversal_v1.json"
DEFAULT_RISING_IMPACT_CONTRACT = ROOT / "config" / "eur_6e_rising_price_impact_continuation_v1.json"
DEFAULT_RISING_IMPACT_REPORT = ROOT / "data" / "eur_6e_rising_price_impact_continuation_v1.json"
DEFAULT_SPOT_LEADS_6E_CONTRACT = ROOT / "config" / "eur_spot_leads_6e_catchup_v1.json"
DEFAULT_SPOT_LEADS_6E_REPORT = ROOT / "data" / "eur_spot_leads_6e_catchup_v1.json"
SOURCE_REPO = "https://github.com/cameronchew-dot/eur-usd-agent.git"
SOURCE_COMMIT = "e168603"
SOURCE_PATH = "config/research_hypothesis_registry.json"


def print_json(payload) -> None:
    print(json.dumps(payload, indent=2, sort_keys=True))


def write_json_atomic(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")
        temporary = Path(handle.name)
    temporary.replace(path)


@contextmanager
def record_supervisor_run(command: str):
    started = time.monotonic()
    payload = {
        "schema": "FX_RESEARCH_SUPERVISOR_RUNTIME_V1",
        "command": command,
        "started_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "status": "RUNNING",
        "lock_wait_seconds": None,
    }
    try:
        yield payload
    except Exception as exc:
        payload["status"] = "ERROR"
        payload["error_type"] = type(exc).__name__
        raise
    else:
        payload["status"] = "OK"
    finally:
        payload["completed_at_utc"] = datetime.now(timezone.utc).isoformat().replace(
            "+00:00", "Z"
        )
        payload["runtime_seconds"] = round(time.monotonic() - started, 6)
        try:
            write_json_atomic(DEFAULT_SUPERVISOR_RUNTIME_STATUS, payload)
        except OSError as exc:
            print(
                f"warning: unable to write supervisor runtime status: {exc}",
                file=sys.stderr,
            )


def main() -> int:
    load_local_env(ROOT / ".env")
    parser = argparse.ArgumentParser(description="FX research system-of-record supervisor")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init-db")
    commands.add_parser("import-genesis")
    commands.add_parser("status")
    commands.add_parser("backlog")
    market = commands.add_parser("register-market-export")
    market.add_argument("manifest", type=Path)
    sync = commands.add_parser("sync-market-exports")
    sync.add_argument("--source-dir", type=Path, default=DEFAULT_MARKET_SOURCE)
    sync.add_argument("--inbox-dir", type=Path, default=DEFAULT_MARKET_INBOX)
    commands.add_parser("market-data-status")
    commands.add_parser("portfolio-opportunity-report")
    strategy_coverage = commands.add_parser("strategy-coverage")
    strategy_coverage.add_argument("--eur-bot-root", type=Path, default=EUR_BOT_ROOT)
    strategy_coverage.add_argument(
        "--contract", type=Path, default=DEFAULT_STRATEGY_COVERAGE_CONTRACT
    )
    strategy_coverage.add_argument("--output", type=Path, default=DEFAULT_STRATEGY_COVERAGE)
    strategy_coverage.add_argument("--no-write", action="store_true")
    futures_status = commands.add_parser("futures-context-status")
    futures_status.add_argument("--contract", type=Path, default=DEFAULT_CME_CONTEXT_CONTRACT)
    commands.add_parser("literature-panel-status")
    commands.add_parser("financing-source-status")
    evidence = commands.add_parser("register-research-evidence")
    evidence.add_argument("manifest", type=Path)
    evidence_sync = commands.add_parser("sync-research-evidence")
    evidence_sync.add_argument("--source-dir", type=Path, default=DEFAULT_EVIDENCE_SOURCE)
    evidence_sync.add_argument("--inbox-dir", type=Path, default=DEFAULT_EVIDENCE_INBOX)
    commands.add_parser("research-evidence-status")
    campaign_register = commands.add_parser("register-campaign")
    campaign_register.add_argument("path", nargs="?", type=Path, default=DEFAULT_CAMPAIGN)
    campaign_approve = commands.add_parser("approve-campaign")
    campaign_approve.add_argument("campaign_id")
    campaign_approve.add_argument("--expected-payload-hash", required=True)
    campaign_approve.add_argument("--approved-by", required=True)
    campaign_approve.add_argument("--reason", required=True)
    campaign_park = commands.add_parser("park-campaign")
    campaign_park.add_argument("campaign_id")
    campaign_park.add_argument("--expected-payload-hash", required=True)
    campaign_park.add_argument("--parked-by", required=True)
    campaign_park.add_argument("--reason", required=True)
    campaign_ready = commands.add_parser("campaign-readiness")
    campaign_ready.add_argument("campaign_id")
    commands.add_parser("campaign-status")
    campaign_run = commands.add_parser("run-campaign")
    campaign_run.add_argument("campaign_id")
    campaign_results = commands.add_parser("experiment-status")
    campaign_results.add_argument("campaign_id")
    campaign_review = commands.add_parser("review-campaign")
    campaign_review.add_argument("campaign_id")
    campaign_review.add_argument(
        "--decision",
        choices=("CONTINUE_CONFIRMATORY", "PARK", "REJECT"),
        required=True,
    )
    campaign_review.add_argument("--reviewed-by", required=True)
    campaign_review.add_argument("--reason", required=True)
    policy_register = commands.add_parser("register-autonomy-policy")
    policy_register.add_argument("path", nargs="?", type=Path, default=DEFAULT_AUTONOMY_POLICY)
    commands.add_parser("automation-status")
    batch_register = commands.add_parser("register-batch")
    batch_register.add_argument("path", nargs="?", type=Path, default=DEFAULT_BATCH)
    commands.add_parser("batch-status")
    batch_add = commands.add_parser("add-campaign-to-batch")
    batch_add.add_argument("batch_id")
    batch_add.add_argument("campaign_id")
    batch_add.add_argument("--added-by", required=True)
    batch_add.add_argument("--reason", required=True)
    refresh = commands.add_parser("refresh-approved-campaigns")
    refresh.add_argument(
        "--trigger",
        choices=("DAILY_SCHEDULE", "EVIDENCE_SYNC_THRESHOLD_CHECK", "MANUAL"),
        default="MANUAL",
    )
    commands.add_parser("proposal-cycle")
    commands.add_parser("proposal-status")
    commands.add_parser("notification-status")
    review = commands.add_parser("review-hypothesis")
    review.add_argument("hypothesis_id")
    review.add_argument(
        "--decision",
        choices=("APPROVE_FOR_CAMPAIGN_DRAFT", "REJECT", "SUPERSEDE"),
        required=True,
    )
    review.add_argument("--reviewed-by", required=True)
    review.add_argument("--reason", required=True)
    motif_matrix = commands.add_parser("motif-build-matrix")
    motif_matrix.add_argument("--contract", type=Path, default=DEFAULT_MOTIF_CONTRACT)
    motif_matrix.add_argument("--inbox-dir", type=Path, default=DEFAULT_MARKET_INBOX)
    motif_matrix.add_argument("--output-dir", type=Path, default=DEFAULT_MOTIF_DIR)
    motif_discover = commands.add_parser("motif-discover")
    motif_discover.add_argument("--contract", type=Path, default=DEFAULT_MOTIF_CONTRACT)
    motif_discover.add_argument("--matrix-metadata", type=Path, required=True)
    motif_discover.add_argument("--output", type=Path, default=DEFAULT_MOTIF_DIR / "latest_discovery.json")
    commands.add_parser("motif-status")
    motif_predeclare = commands.add_parser("motif-predeclare")
    motif_predeclare.add_argument("--selection", type=Path, default=DEFAULT_MOTIF_PREDECLARATION)
    motif_predeclare.add_argument("--discovery", type=Path, default=DEFAULT_MOTIF_DIR / "latest_discovery.json")
    motif_protocol = commands.add_parser("motif-register-evaluation")
    motif_protocol.add_argument("--protocol", type=Path, default=DEFAULT_MOTIF_EVALUATION_PROTOCOL)
    motif_protocol.add_argument("--predeclaration", type=Path, default=DEFAULT_MOTIF_PREDECLARATION)
    motif_evaluate = commands.add_parser("motif-evaluate-development")
    motif_evaluate.add_argument("--contract", type=Path, default=DEFAULT_MOTIF_CONTRACT)
    motif_evaluate.add_argument("--predeclaration", type=Path, default=DEFAULT_MOTIF_PREDECLARATION)
    motif_evaluate.add_argument("--protocol", type=Path, default=DEFAULT_MOTIF_EVALUATION_PROTOCOL)
    motif_evaluate.add_argument("--discovery", type=Path, default=DEFAULT_MOTIF_DIR / "latest_discovery.json")
    motif_evaluate.add_argument("--matrix-metadata", type=Path, required=True)
    motif_evaluate.add_argument("--inbox-dir", type=Path, default=DEFAULT_MARKET_INBOX)
    motif_evaluate.add_argument("--output-dir", type=Path, default=DEFAULT_MOTIF_DIR)
    context_audit = commands.add_parser("context-coverage-audit")
    context_audit.add_argument("--contract", type=Path, default=DEFAULT_CONTEXT_CONTRACT)
    context_audit.add_argument("--inbox-dir", type=Path, default=DEFAULT_MARKET_INBOX)
    context_matrix = commands.add_parser("context-build-matrix")
    context_matrix.add_argument("--contract", type=Path, default=DEFAULT_CONTEXT_CONTRACT)
    context_matrix.add_argument("--inbox-dir", type=Path, default=DEFAULT_MARKET_INBOX)
    context_matrix.add_argument("--output-dir", type=Path, default=DEFAULT_CONTEXT_DIR)
    context_discover = commands.add_parser("context-discover")
    context_discover.add_argument("--contract", type=Path, default=DEFAULT_CONTEXT_CONTRACT)
    context_discover.add_argument("--matrix-metadata", type=Path, required=True)
    context_discover.add_argument("--output", type=Path, default=DEFAULT_CONTEXT_DIR / "latest_discovery.json")
    commands.add_parser("context-discovery-status")
    context_predeclare = commands.add_parser("context-predeclare")
    context_predeclare.add_argument("--selection", type=Path, default=DEFAULT_CONTEXT_PREDECLARATION)
    context_predeclare.add_argument("--discovery", type=Path, default=DEFAULT_CONTEXT_DIR / "latest_discovery.json")
    context_protocol = commands.add_parser("context-register-evaluation")
    context_protocol.add_argument("--protocol", type=Path, default=DEFAULT_CONTEXT_EVALUATION_PROTOCOL)
    context_protocol.add_argument("--predeclaration", type=Path, default=DEFAULT_CONTEXT_PREDECLARATION)
    context_evaluate = commands.add_parser("context-evaluate-development")
    context_evaluate.add_argument("--contract", type=Path, default=DEFAULT_CONTEXT_CONTRACT)
    context_evaluate.add_argument("--predeclaration", type=Path, default=DEFAULT_CONTEXT_PREDECLARATION)
    context_evaluate.add_argument("--protocol", type=Path, default=DEFAULT_CONTEXT_EVALUATION_PROTOCOL)
    context_evaluate.add_argument("--discovery", type=Path, default=DEFAULT_CONTEXT_DIR / "latest_discovery.json")
    context_evaluate.add_argument("--matrix-metadata", type=Path, required=True)
    context_evaluate.add_argument("--inbox-dir", type=Path, default=DEFAULT_MARKET_INBOX)
    context_evaluate.add_argument("--output-dir", type=Path, default=DEFAULT_CONTEXT_DIR)
    context_export = commands.add_parser("context-export-labels")
    context_export.add_argument("--contract", type=Path, default=DEFAULT_CONTEXT_CONTRACT)
    context_export.add_argument("--discovery", type=Path, default=DEFAULT_CONTEXT_DIR / "latest_discovery.json")
    context_export.add_argument("--matrix-metadata", type=Path, required=True)
    context_export.add_argument("--output", type=Path, default=DEFAULT_CONTEXT_LABEL_EXPORT)
    result_sync = commands.add_parser("sync-research-results")
    result_sync.add_argument("--source-dir", type=Path, default=DEFAULT_RESULT_SOURCE)
    result_sync.add_argument("--inbox-dir", type=Path, default=DEFAULT_RESULT_INBOX)
    commands.add_parser("research-result-status")
    commands.add_parser("pair-research-inventory")
    forensics = commands.add_parser("cross-system-edge-forensics")
    forensics.add_argument("--agent-db", type=Path, default=DEFAULT_EUR_AGENT_DB)
    forensics.add_argument(
        "--agent-experiment", type=Path, default=DEFAULT_EUR_AGENT_EXPERIMENT
    )
    forensics.add_argument(
        "--eur-profile-validation", type=Path, default=DEFAULT_EUR_PROFILE_VALIDATION
    )
    forensics.add_argument(
        "--eur-profile-dated", type=Path, default=DEFAULT_EUR_PROFILE_DATED
    )
    forensics.add_argument("--output", type=Path, default=DEFAULT_EDGE_FORENSICS)
    signal_forensics = commands.add_parser("signal-context-forensics")
    signal_forensics.add_argument(
        "--evidence-inbox", type=Path, default=DEFAULT_EVIDENCE_INBOX
    )
    signal_forensics.add_argument(
        "--output", type=Path, default=DEFAULT_SIGNAL_CONTEXT_FORENSICS
    )
    signal_forensics.add_argument(
        "--regime-enrichment", type=Path, default=DEFAULT_SIGNAL_REGIME_ENRICHMENT
    )
    signal_forensics.add_argument("--instrument", default="EUR_USD")
    signal_forensics.add_argument("--minimum-slice-count", type=int, default=5)
    family_meta = commands.add_parser("family-meta-label-study")
    family_meta.add_argument("--manifest", type=Path, default=DEFAULT_FAMILY_META_LABEL_MANIFEST)
    family_meta.add_argument("--contract", type=Path, default=DEFAULT_FAMILY_META_LABEL_CONTRACT)
    family_meta.add_argument("--output", type=Path, default=DEFAULT_FAMILY_META_LABEL_REPORT)
    family_meta.add_argument("--no-write", action="store_true")
    family_context = commands.add_parser("family-context-v2-coverage")
    family_context.add_argument("--evidence-manifest", type=Path, default=DEFAULT_FAMILY_META_LABEL_MANIFEST)
    family_context.add_argument("--context-coverage", type=Path, default=DEFAULT_FAMILY_CONTEXT_V2_EXPORT)
    family_context.add_argument("--cme-manifest", type=Path, default=DEFAULT_CME_6E_CONTINUOUS_MANIFEST)
    family_context.add_argument("--contract", type=Path, default=DEFAULT_FAMILY_CONTEXT_V2_CONTRACT)
    family_context.add_argument("--output", type=Path, default=DEFAULT_FAMILY_CONTEXT_V2_REPORT)
    family_context.add_argument("--no-write", action="store_true")
    family_v2 = commands.add_parser("family-markov-cme-v2")
    family_v2.add_argument("--evidence-manifest", type=Path, default=DEFAULT_FAMILY_META_LABEL_MANIFEST)
    family_v2.add_argument("--context-manifest", type=Path, default=DEFAULT_FAMILY_CONTEXT_V2_FEATURE_MANIFEST)
    family_v2.add_argument("--cme-manifest", type=Path, default=DEFAULT_CME_6E_CONTINUOUS_MANIFEST)
    family_v2.add_argument("--contract", type=Path, default=DEFAULT_FAMILY_MARKOV_CME_V2_CONTRACT)
    family_v2.add_argument("--output", type=Path, default=DEFAULT_FAMILY_MARKOV_CME_V2_REPORT)
    family_v2.add_argument("--no-write", action="store_true")
    family_htf = commands.add_parser("family-garch-cme-htf")
    family_htf.add_argument("--evidence-manifest", type=Path, default=DEFAULT_FAMILY_META_LABEL_MANIFEST)
    family_htf.add_argument("--context-manifest", type=Path, default=DEFAULT_FAMILY_CONTEXT_V2_FEATURE_MANIFEST)
    family_htf.add_argument("--cme-manifest", type=Path, default=DEFAULT_CME_6E_CONTINUOUS_MANIFEST)
    family_htf.add_argument("--contract", type=Path, default=DEFAULT_FAMILY_GARCH_CME_HTF_CONTRACT)
    family_htf.add_argument("--output", type=Path, default=DEFAULT_FAMILY_GARCH_CME_HTF_REPORT)
    family_htf.add_argument("--no-write", action="store_true")
    london_fix = commands.add_parser("london-fix-inventory-reversal")
    london_fix.add_argument("--spot-manifest", type=Path, default=DEFAULT_LONDON_FIX_SPOT_MANIFEST)
    london_fix.add_argument("--cme-manifest", type=Path, default=DEFAULT_CME_6E_CONTINUOUS_MANIFEST)
    london_fix.add_argument("--contract", type=Path, default=DEFAULT_LONDON_FIX_CONTRACT)
    london_fix.add_argument("--output", type=Path, default=DEFAULT_LONDON_FIX_REPORT)
    london_fix.add_argument("--no-write", action="store_true")
    absorption = commands.add_parser("cme-absorption-reversal")
    absorption.add_argument("--spot-manifest", type=Path, default=DEFAULT_LONDON_FIX_SPOT_MANIFEST)
    absorption.add_argument("--cme-manifest", type=Path, default=DEFAULT_CME_6E_CONTINUOUS_MANIFEST)
    absorption.add_argument("--contract", type=Path, default=DEFAULT_CME_ABSORPTION_CONTRACT)
    absorption.add_argument("--output", type=Path, default=DEFAULT_CME_ABSORPTION_REPORT)
    absorption.add_argument("--no-write", action="store_true")
    bond_catchup = commands.add_parser("bond-spread-catchup")
    bond_catchup.add_argument("--spot-manifest", type=Path, default=DEFAULT_BOND_CATCHUP_SPOT_MANIFEST)
    bond_catchup.add_argument("--germany-manifest", type=Path, default=DEFAULT_BOND_CATCHUP_GERMANY_MANIFEST)
    bond_catchup.add_argument("--us-manifest", type=Path, default=DEFAULT_BOND_CATCHUP_US_MANIFEST)
    bond_catchup.add_argument("--contract", type=Path, default=DEFAULT_BOND_CATCHUP_CONTRACT)
    bond_catchup.add_argument("--output", type=Path, default=DEFAULT_BOND_CATCHUP_REPORT)
    bond_catchup.add_argument("--no-write", action="store_true")
    bond_catchup_v2 = commands.add_parser("bond-spread-catchup-v2")
    bond_catchup_v2.add_argument("--spot-manifest", type=Path, default=DEFAULT_BOND_CATCHUP_SPOT_MANIFEST)
    bond_catchup_v2.add_argument("--germany-manifest", type=Path, default=DEFAULT_BOND_CATCHUP_GERMANY_MANIFEST)
    bond_catchup_v2.add_argument("--us-manifest", type=Path, default=DEFAULT_BOND_CATCHUP_US_MANIFEST)
    bond_catchup_v2.add_argument("--contract", type=Path, default=DEFAULT_BOND_CATCHUP_V2_CONTRACT)
    bond_catchup_v2.add_argument("--tail-policy", type=Path, default=DEFAULT_TAIL_RISK_V2_POLICY)
    bond_catchup_v2.add_argument("--output", type=Path, default=DEFAULT_BOND_CATCHUP_V2_REPORT)
    bond_catchup_v2.add_argument("--no-write", action="store_true")
    dislocation = commands.add_parser("spot-6e-dislocation-repair")
    dislocation.add_argument("--spot-manifest", type=Path, default=DEFAULT_LONDON_FIX_SPOT_MANIFEST)
    dislocation.add_argument("--cme-manifest", type=Path, default=DEFAULT_CME_6E_CONTINUOUS_MANIFEST)
    dislocation.add_argument("--contract", type=Path, default=DEFAULT_SPOT_6E_DISLOCATION_CONTRACT)
    dislocation.add_argument("--tail-policy", type=Path, default=DEFAULT_TAIL_RISK_V2_POLICY)
    dislocation.add_argument("--output", type=Path, default=DEFAULT_SPOT_6E_DISLOCATION_REPORT)
    dislocation.add_argument("--no-write", action="store_true")
    ecb_fix = commands.add_parser("ecb-fix-inventory-reversal")
    ecb_fix.add_argument("--spot-manifest", type=Path, default=DEFAULT_LONDON_FIX_SPOT_MANIFEST)
    ecb_fix.add_argument("--cme-manifest", type=Path, default=DEFAULT_CME_6E_CONTINUOUS_MANIFEST)
    ecb_fix.add_argument("--contract", type=Path, default=DEFAULT_ECB_FIX_CONTRACT)
    ecb_fix.add_argument("--tail-policy", type=Path, default=DEFAULT_TAIL_RISK_V2_POLICY)
    ecb_fix.add_argument("--output", type=Path, default=DEFAULT_ECB_FIX_REPORT)
    ecb_fix.add_argument("--no-write", action="store_true")
    post_news = commands.add_parser("post-news-rates-fx-disagreement")
    post_news.add_argument("--spot-manifest", type=Path, default=DEFAULT_BOND_CATCHUP_SPOT_MANIFEST)
    post_news.add_argument("--germany-manifest", type=Path, default=DEFAULT_BOND_CATCHUP_GERMANY_MANIFEST)
    post_news.add_argument("--us-manifest", type=Path, default=DEFAULT_BOND_CATCHUP_US_MANIFEST)
    post_news.add_argument("--calendar-manifest", type=Path, default=DEFAULT_POST_NEWS_CALENDAR_MANIFEST)
    post_news.add_argument("--contract", type=Path, default=DEFAULT_POST_NEWS_CONTRACT)
    post_news.add_argument("--tail-policy", type=Path, default=DEFAULT_TAIL_RISK_V2_POLICY)
    post_news.add_argument("--output", type=Path, default=DEFAULT_POST_NEWS_REPORT)
    post_news.add_argument("--no-write", action="store_true")
    tokyo_fix = commands.add_parser("tokyo-fix-reversal")
    tokyo_fix.add_argument("--spot-manifest", type=Path, default=DEFAULT_USDJPY_SPOT_MANIFEST)
    tokyo_fix.add_argument("--cme-manifest", type=Path, default=DEFAULT_CME_6J_CONTINUOUS_MANIFEST)
    tokyo_fix.add_argument("--holiday-manifest", type=Path, default=DEFAULT_JAPAN_HOLIDAY_MANIFEST)
    tokyo_fix.add_argument("--contract", type=Path, default=DEFAULT_TOKYO_FIX_CONTRACT)
    tokyo_fix.add_argument("--tail-policy", type=Path, default=DEFAULT_TAIL_RISK_V2_POLICY)
    tokyo_fix.add_argument("--output", type=Path, default=DEFAULT_TOKYO_FIX_REPORT)
    tokyo_fix.add_argument("--no-write", action="store_true")
    falling_impact = commands.add_parser("falling-price-impact-reversal")
    falling_impact.add_argument("--spot-manifest", type=Path, default=DEFAULT_EUR_M15_HISTORICAL_MANIFEST)
    falling_impact.add_argument("--cme-manifest", type=Path, default=DEFAULT_CME_6E_CONTINUOUS_MANIFEST)
    falling_impact.add_argument("--contract", type=Path, default=DEFAULT_FALLING_IMPACT_CONTRACT)
    falling_impact.add_argument("--tail-policy", type=Path, default=DEFAULT_TAIL_RISK_V2_POLICY)
    falling_impact.add_argument("--output", type=Path, default=DEFAULT_FALLING_IMPACT_REPORT)
    falling_impact.add_argument("--no-write", action="store_true")
    rising_impact = commands.add_parser("rising-price-impact-continuation")
    rising_impact.add_argument("--spot-manifest", type=Path, default=DEFAULT_EUR_M15_HISTORICAL_MANIFEST)
    rising_impact.add_argument("--cme-manifest", type=Path, default=DEFAULT_CME_6E_CONTINUOUS_MANIFEST)
    rising_impact.add_argument("--contract", type=Path, default=DEFAULT_RISING_IMPACT_CONTRACT)
    rising_impact.add_argument("--tail-policy", type=Path, default=DEFAULT_TAIL_RISK_V2_POLICY)
    rising_impact.add_argument("--output", type=Path, default=DEFAULT_RISING_IMPACT_REPORT)
    rising_impact.add_argument("--no-write", action="store_true")
    spot_leads_6e = commands.add_parser("spot-leads-6e-catchup")
    spot_leads_6e.add_argument("--spot-manifest", type=Path, default=DEFAULT_EUR_M15_HISTORICAL_MANIFEST)
    spot_leads_6e.add_argument("--cme-manifest", type=Path, default=DEFAULT_CME_6E_CONTINUOUS_MANIFEST)
    spot_leads_6e.add_argument("--contract", type=Path, default=DEFAULT_SPOT_LEADS_6E_CONTRACT)
    spot_leads_6e.add_argument("--tail-policy", type=Path, default=DEFAULT_TAIL_RISK_V2_POLICY)
    spot_leads_6e.add_argument("--output", type=Path, default=DEFAULT_SPOT_LEADS_6E_REPORT)
    spot_leads_6e.add_argument("--no-write", action="store_true")
    regime_enrichment = commands.add_parser("signal-regime-enrichment")
    regime_enrichment.add_argument(
        "--evidence-inbox", type=Path, default=DEFAULT_EVIDENCE_INBOX
    )
    regime_enrichment.add_argument(
        "--market-inbox", type=Path, default=DEFAULT_MARKET_INBOX
    )
    regime_enrichment.add_argument(
        "--output", type=Path, default=DEFAULT_SIGNAL_REGIME_ENRICHMENT
    )
    exit_management = commands.add_parser("exit-management-research")
    exit_management.add_argument(
        "--evidence-inbox", type=Path, default=DEFAULT_EVIDENCE_INBOX
    )
    exit_management.add_argument(
        "--market-inbox", type=Path, default=DEFAULT_MARKET_INBOX
    )
    exit_management.add_argument(
        "--contract", type=Path, default=DEFAULT_EXIT_MANAGEMENT_CONTRACT
    )
    exit_management.add_argument(
        "--output", type=Path, default=DEFAULT_EXIT_MANAGEMENT_REPORT
    )
    args = parser.parse_args()

    process_lock_timeout = float(
        os.getenv("FX_RESEARCH_DB_LOCK_TIMEOUT_SECONDS", "1800")
    )
    with record_supervisor_run(args.command) as run_metrics, database_process_lock(
        args.db,
        timeout_seconds=process_lock_timeout,
    ) as lock_metrics, connect(args.db) as connection:
        run_metrics["lock_wait_seconds"] = lock_metrics["wait_seconds"]
        if args.command == "init-db":
            print_json(status(connection))
        elif args.command == "import-genesis":
            print_json(
                import_genesis(
                    connection,
                    DEFAULT_GENESIS,
                    SOURCE_REPO,
                    SOURCE_COMMIT,
                    SOURCE_PATH,
                )
            )
        elif args.command == "status":
            print_json(status(connection))
        elif args.command == "backlog":
            print_json(backlog(connection))
        elif args.command == "register-market-export":
            print_json(register_manifest(connection, args.manifest))
        elif args.command == "sync-market-exports":
            result = sync_market_exports(connection, args.source_dir, args.inbox_dir)
            notifications = notify_ingest_failures(connection, "MARKET_DATA", result)
            quality = market_data_status(connection)
            write_json_atomic(DEFAULT_MARKET_SYNC_STATUS, result)
            write_json_atomic(DEFAULT_MARKET_DATA_STATUS, quality)
            print_json({"sync": result, "quality": quality, "notifications": notifications})
        elif args.command == "market-data-status":
            result = market_data_status(connection)
            write_json_atomic(DEFAULT_MARKET_DATA_STATUS, result)
            print_json(result)
        elif args.command == "portfolio-opportunity-report":
            result = build_portfolio_opportunity_report(connection, DEFAULT_EVIDENCE_INBOX)
            write_json_atomic(DEFAULT_PORTFOLIO_STATUS, result)
            print_json(result)
        elif args.command == "strategy-coverage":
            result = build_strategy_coverage(
                connection,
                eur_bot_root=args.eur_bot_root,
                contract_path=args.contract,
            )
            if not args.no_write:
                write_json_atomic(args.output, result)
            print_json(result)
        elif args.command == "futures-context-status":
            print_json(futures_context_status(connection, args.contract))
        elif args.command == "literature-panel-status":
            print_json(panel_status(connection, DEFAULT_MARKET_INBOX))
        elif args.command == "financing-source-status":
            print_json(audit_paths(DEFAULT_FINANCING_SOURCE_CATALOG, DEFAULT_LITERATURE_PANEL_CONTRACT))
        elif args.command == "register-research-evidence":
            print_json(register_evidence_manifest(connection, args.manifest))
        elif args.command == "sync-research-evidence":
            result = sync_evidence_exports(connection, args.source_dir, args.inbox_dir)
            notifications = notify_ingest_failures(connection, "RESEARCH_EVIDENCE", result)
            quality = evidence_status(connection)
            threshold_refresh = None
            if connection.execute("SELECT COUNT(*) AS n FROM autonomy_policies").fetchone()["n"]:
                if result["inserted_count"]:
                    threshold_refresh = refresh_approved_campaigns(
                        connection,
                        args.inbox_dir,
                        market_inbox=DEFAULT_MARKET_INBOX,
                        trigger="EVIDENCE_SYNC_THRESHOLD_CHECK",
                        changed_instruments=result["changed_instruments"],
                        changed_data_classes=result["changed_data_classes"],
                    )
                else:
                    threshold_refresh = {
                        "schema": "FX_RESEARCH_AUTOMATED_REFRESH_V1",
                        "trigger": "EVIDENCE_SYNC_THRESHOLD_CHECK",
                        "refresh_status": "SKIPPED_NO_NEW_EVIDENCE",
                        "approved_campaign_count": 0,
                        "campaigns": [],
                        "automatic_promotion_allowed": False,
                        "downstream_authority": "NONE",
                    }
                notifications.extend(
                    notify_new_campaign_episodes(connection, threshold_refresh)
                )
                notifications.extend(notify_gate_crossings(connection, threshold_refresh))
            write_json_atomic(DEFAULT_EVIDENCE_SYNC_STATUS, result)
            write_json_atomic(DEFAULT_EVIDENCE_STATUS, quality)
            print_json({"sync": result, "quality": quality, "threshold_refresh": threshold_refresh, "notifications": notifications})
        elif args.command == "research-evidence-status":
            result = evidence_status(connection)
            write_json_atomic(DEFAULT_EVIDENCE_STATUS, result)
            print_json(result)
        elif args.command == "register-campaign":
            print_json(register_campaign(connection, args.path))
        elif args.command == "approve-campaign":
            print_json(
                approve_campaign(
                    connection,
                    args.campaign_id,
                    expected_payload_hash=args.expected_payload_hash,
                    approved_by=args.approved_by,
                    reason=args.reason,
                )
            )
        elif args.command == "park-campaign":
            print_json(
                park_campaign(
                    connection,
                    args.campaign_id,
                    expected_payload_hash=args.expected_payload_hash,
                    parked_by=args.parked_by,
                    reason=args.reason,
                )
            )
        elif args.command == "campaign-readiness":
            print_json(campaign_data_readiness(connection, args.campaign_id))
        elif args.command == "campaign-status":
            result = campaign_report(connection)
            write_json_atomic(DEFAULT_CAMPAIGN_STATUS, result)
            print_json(result)
        elif args.command == "run-campaign":
            print_json(
                run_campaign(
                    connection,
                    args.campaign_id,
                    DEFAULT_EVIDENCE_INBOX,
                    market_inbox_dir=DEFAULT_MARKET_INBOX,
                )
            )
        elif args.command == "experiment-status":
            print_json(experiment_report(connection, args.campaign_id))
        elif args.command == "review-campaign":
            print_json(
                review_campaign(
                    connection,
                    args.campaign_id,
                    decision=args.decision,
                    reviewed_by=args.reviewed_by,
                    reason=args.reason,
                )
            )
        elif args.command == "register-autonomy-policy":
            print_json(register_policy(connection, args.path))
        elif args.command == "automation-status":
            result = automation_status(connection)
            write_json_atomic(DEFAULT_AUTOMATION_STATUS, result)
            print_json(result)
        elif args.command == "register-batch":
            print_json(register_batch(connection, args.path))
        elif args.command == "batch-status":
            print_json(batch_report(connection))
        elif args.command == "add-campaign-to-batch":
            print_json(
                add_campaign_to_batch(
                    connection,
                    args.batch_id,
                    args.campaign_id,
                    added_by=args.added_by,
                    reason=args.reason,
                )
            )
        elif args.command == "refresh-approved-campaigns":
            result = refresh_approved_campaigns(
                connection,
                DEFAULT_EVIDENCE_INBOX,
                market_inbox=DEFAULT_MARKET_INBOX,
                trigger=args.trigger,
            )
            notifications = notify_new_campaign_episodes(connection, result)
            notifications.extend(notify_gate_crossings(connection, result))
            print_json({**result, "notifications": notifications})
        elif args.command == "proposal-cycle":
            result = run_proposal_cycle(connection)
            notifications = notify_proposals_for_review(connection, result)
            write_json_atomic(DEFAULT_PROPOSAL_STATUS, proposal_status(connection))
            print_json({**result, "notifications": notifications})
        elif args.command == "proposal-status":
            result = proposal_status(connection)
            write_json_atomic(DEFAULT_PROPOSAL_STATUS, result)
            print_json(result)
        elif args.command == "notification-status":
            print_json(notification_status(connection))
        elif args.command == "review-hypothesis":
            print_json(
                review_hypothesis(
                    connection,
                    args.hypothesis_id,
                    decision=args.decision,
                    reviewed_by=args.reviewed_by,
                    reason=args.reason,
                )
            )
        elif args.command == "motif-build-matrix":
            print_json(
                build_feature_matrix(
                    connection,
                    contract_path=args.contract,
                    inbox_dir=args.inbox_dir,
                    output_dir=args.output_dir,
                )
            )
        elif args.command == "motif-discover":
            print_json(
                run_discovery(
                    connection,
                    contract_path=args.contract,
                    matrix_metadata_path=args.matrix_metadata,
                    output_path=args.output,
                )
            )
        elif args.command == "motif-status":
            print_json(motif_status(connection))
        elif args.command == "motif-predeclare":
            print_json(
                register_predeclaration(
                    connection,
                    selection_path=args.selection,
                    discovery_path=args.discovery,
                )
            )
        elif args.command == "motif-register-evaluation":
            print_json(
                register_evaluation_protocol(
                    connection,
                    protocol_path=args.protocol,
                    predeclaration_path=args.predeclaration,
                )
            )
        elif args.command == "motif-evaluate-development":
            print_json(
                evaluate_development(
                    connection,
                    contract_path=args.contract,
                    predeclaration_path=args.predeclaration,
                    protocol_path=args.protocol,
                    discovery_path=args.discovery,
                    matrix_metadata_path=args.matrix_metadata,
                    inbox_dir=args.inbox_dir,
                    output_dir=args.output_dir,
                )
            )
        elif args.command == "context-coverage-audit":
            result = audit_context_coverage(
                connection,
                contract_path=args.contract,
                inbox_dir=args.inbox_dir,
            )
            write_json_atomic(DEFAULT_CONTEXT_COVERAGE_STATUS, result)
            print_json(result)
        elif args.command == "context-build-matrix":
            print_json(
                build_context_feature_matrix(
                    connection,
                    contract_path=args.contract,
                    inbox_dir=args.inbox_dir,
                    output_dir=args.output_dir,
                )
            )
        elif args.command == "context-discover":
            print_json(
                run_context_discovery(
                    connection,
                    contract_path=args.contract,
                    matrix_metadata_path=args.matrix_metadata,
                    output_path=args.output,
                )
            )
        elif args.command == "context-discovery-status":
            print_json(context_discovery_status(connection))
        elif args.command == "context-predeclare":
            print_json(
                register_context_predeclaration(
                    connection,
                    selection_path=args.selection,
                    discovery_path=args.discovery,
                )
            )
        elif args.command == "context-register-evaluation":
            print_json(
                register_context_evaluation_protocol(
                    connection,
                    protocol_path=args.protocol,
                    predeclaration_path=args.predeclaration,
                )
            )
        elif args.command == "context-evaluate-development":
            print_json(
                evaluate_context_development(
                    connection,
                    contract_path=args.contract,
                    predeclaration_path=args.predeclaration,
                    protocol_path=args.protocol,
                    discovery_path=args.discovery,
                    matrix_metadata_path=args.matrix_metadata,
                    inbox_dir=args.inbox_dir,
                    output_dir=args.output_dir,
                )
            )
        elif args.command == "context-export-labels":
            print_json(
                export_context_labels(
                    contract_path=args.contract,
                    discovery_path=args.discovery,
                    matrix_metadata_path=args.matrix_metadata,
                    output_path=args.output,
                )
            )
        elif args.command == "sync-research-results":
            result = sync_packages(connection, args.source_dir, args.inbox_dir)
            notifications = notify_ingest_failures(connection, "RESEARCH_RESULTS", result)
            status_payload = result_status(connection)
            write_json_atomic(DEFAULT_RESULT_STATUS, status_payload)
            status_summary = {
                key: value for key, value in status_payload.items() if key != "results"
            }
            print_json({"sync": result, "status": status_summary, "notifications": notifications})
        elif args.command == "research-result-status":
            status_payload = result_status(connection)
            write_json_atomic(DEFAULT_RESULT_STATUS, status_payload)
            print_json(status_payload)
        elif args.command == "pair-research-inventory":
            inventory = pair_research_inventory(connection)
            write_json_atomic(DEFAULT_PAIR_RESEARCH_INVENTORY, inventory)
            print_json(inventory)
        elif args.command == "cross-system-edge-forensics":
            report = build_cross_system_edge_forensics(
                connection,
                agent_db_path=args.agent_db,
                agent_experiment_contract_path=args.agent_experiment,
                eur_profile_validation_path=args.eur_profile_validation,
                eur_profile_dated_path=args.eur_profile_dated,
            )
            write_json_atomic(args.output, report)
            print_json(report)
        elif args.command == "signal-context-forensics":
            enrichment = (
                json.loads(args.regime_enrichment.read_text(encoding="utf-8"))
                if args.regime_enrichment.is_file()
                else None
            )
            report = build_signal_context_forensics(
                connection,
                args.evidence_inbox,
                instrument=args.instrument,
                minimum_slice_count=max(1, args.minimum_slice_count),
                regime_enrichment=enrichment,
            )
            write_json_atomic(args.output, report)
            print_json(report)
        elif args.command == "family-meta-label-study":
            report = run_family_meta_label_study(args.manifest, args.contract)
            if not args.no_write:
                write_json_atomic(args.output, report)
            print_json(report)
        elif args.command == "family-context-v2-coverage":
            report = build_family_context_v2_coverage(
                args.evidence_manifest, args.context_coverage,
                args.cme_manifest, args.contract,
            )
            if not args.no_write:
                write_json_atomic(args.output, report)
            print_json(report)
        elif args.command == "family-markov-cme-v2":
            report = run_family_markov_cme_v2(
                args.evidence_manifest, args.context_manifest,
                args.cme_manifest, args.contract,
            )
            if not args.no_write:
                write_json_atomic(args.output, report)
            print_json(report)
        elif args.command == "family-garch-cme-htf":
            report = run_family_garch_cme_htf_v1(
                args.evidence_manifest, args.context_manifest,
                args.cme_manifest, args.contract,
            )
            if not args.no_write:
                write_json_atomic(args.output, report)
            print_json(report)
        elif args.command == "london-fix-inventory-reversal":
            report = run_london_fix_inventory_reversal(
                args.spot_manifest, args.cme_manifest, args.contract,
            )
            if not args.no_write:
                write_json_atomic(args.output, report)
            print_json(report)
        elif args.command == "cme-absorption-reversal":
            report = run_cme_absorption_reversal(
                args.spot_manifest, args.cme_manifest, args.contract,
            )
            if not args.no_write:
                write_json_atomic(args.output, report)
            print_json(report)
        elif args.command == "bond-spread-catchup":
            report = run_bond_spread_catchup(
                args.spot_manifest,
                args.germany_manifest,
                args.us_manifest,
                args.contract,
            )
            if not args.no_write:
                write_json_atomic(args.output, report)
            print_json(report)
        elif args.command == "bond-spread-catchup-v2":
            report = run_bond_spread_catchup_v2(
                args.spot_manifest,
                args.germany_manifest,
                args.us_manifest,
                args.contract,
                args.tail_policy,
            )
            if not args.no_write:
                write_json_atomic(args.output, report)
            print_json(report)
        elif args.command == "spot-6e-dislocation-repair":
            report = run_spot_6e_dislocation(
                args.spot_manifest,
                args.cme_manifest,
                args.contract,
                args.tail_policy,
            )
            if not args.no_write:
                write_json_atomic(args.output, report)
            print_json(report)
        elif args.command == "ecb-fix-inventory-reversal":
            report = run_ecb_fix_inventory_reversal(
                args.spot_manifest,
                args.cme_manifest,
                args.contract,
                args.tail_policy,
            )
            if not args.no_write:
                write_json_atomic(args.output, report)
            print_json(report)
        elif args.command == "post-news-rates-fx-disagreement":
            report = run_post_news_rates_fx_disagreement(
                args.spot_manifest,
                args.germany_manifest,
                args.us_manifest,
                args.calendar_manifest,
                args.contract,
                args.tail_policy,
            )
            if not args.no_write:
                write_json_atomic(args.output, report)
            print_json(report)
        elif args.command == "tokyo-fix-reversal":
            report = run_tokyo_fix_reversal(
                args.spot_manifest,
                args.cme_manifest,
                args.holiday_manifest,
                args.contract,
                args.tail_policy,
            )
            if not args.no_write:
                write_json_atomic(args.output, report)
            print_json(report)
        elif args.command == "falling-price-impact-reversal":
            report = run_falling_price_impact_reversal(
                args.spot_manifest,
                args.cme_manifest,
                args.contract,
                args.tail_policy,
            )
            if not args.no_write:
                write_json_atomic(args.output, report)
            print_json(report)
        elif args.command == "rising-price-impact-continuation":
            report = run_rising_price_impact_continuation(
                args.spot_manifest,
                args.cme_manifest,
                args.contract,
                args.tail_policy,
            )
            if not args.no_write:
                write_json_atomic(args.output, report)
            print_json(report)
        elif args.command == "spot-leads-6e-catchup":
            report = run_spot_leads_6e_catchup(
                args.spot_manifest,
                args.cme_manifest,
                args.contract,
                args.tail_policy,
            )
            if not args.no_write:
                write_json_atomic(args.output, report)
            print_json(report)
        elif args.command == "signal-regime-enrichment":
            enrichment = build_regime_enrichment(
                connection,
                args.evidence_inbox,
                args.market_inbox,
            )
            write_json_atomic(args.output, enrichment)
            print_json(enrichment)
        elif args.command == "exit-management-research":
            contract = json.loads(args.contract.read_text(encoding="utf-8"))
            report = build_exit_management_report(
                connection,
                args.evidence_inbox,
                args.market_inbox,
                contract,
            )
            write_json_atomic(args.output, report)
            print_json(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

