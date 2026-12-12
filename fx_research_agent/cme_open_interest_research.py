from __future__ import annotations

import hashlib
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow.dataset as ds

from .motif_evaluation import _sign_flip_p_value


PROTOCOL_SCHEMA = "CME_FX_PRICE_OPEN_INTEREST_EVALUATION_PROTOCOL_V1"
RESULT_SCHEMA = "CME_FX_PRICE_OPEN_INTEREST_RESEARCH_RESULT_V1"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_protocol(root: Path, campaign_path: Path, protocol_path: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    campaign = json.loads(campaign_path.read_text(encoding="utf-8"))
    protocol = json.loads(protocol_path.read_text(encoding="utf-8"))
    if protocol.get("schema") != PROTOCOL_SCHEMA:
        raise ValueError("unsupported CME open-interest evaluation protocol")
    if protocol.get("campaign_id") != campaign.get("campaign_id"):
        raise ValueError("evaluation protocol references the wrong campaign")
    if protocol.get("campaign_file_sha256") != _sha256(campaign_path):
        raise ValueError("evaluation protocol campaign hash mismatch")
    continuous_manifest = root / "data/derived/databento_continuous/6E" / protocol["continuous_build_id"] / "6e.causal-continuous.market.manifest.json"
    oi_manifest = root / "data/derived/cme_open_interest_state/6E" / protocol["open_interest_state_build_id"] / "6e.causal-open-interest-state.market.manifest.json"
    if _sha256(continuous_manifest) != protocol.get("continuous_manifest_sha256"):
        raise ValueError("evaluation protocol continuous-data hash mismatch")
    if _sha256(oi_manifest) != protocol.get("open_interest_state_manifest_sha256"):
        raise ValueError("evaluation protocol open-interest-data hash mismatch")
    authority = protocol.get("authority") or {}
    if authority.get("research_only") is not True or authority.get("paper_or_live_authority") is not False:
        raise ValueError("open-interest evaluation protocol must remain research-only")
    return campaign, protocol


def _load_bars(path: Path, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    dataset = ds.dataset(path)
    table = dataset.to_table(
        filter=(ds.field("event_time_utc") >= start.to_pydatetime()) & (ds.field("event_time_utc") < end.to_pydatetime()),
        columns=["event_time_utc", "session_date", "adjusted_open", "adjusted_high", "adjusted_low", "adjusted_close"],
    )
    frame = table.to_pandas()
    frame["event_time_utc"] = pd.to_datetime(frame["event_time_utc"], utc=True)
    frame.sort_values("event_time_utc", inplace=True)
    return frame.reset_index(drop=True)


def _daily_bars(bars: pd.DataFrame) -> pd.DataFrame:
    daily = bars.groupby("session_date", sort=True).agg(
        open=("adjusted_open", "first"), high=("adjusted_high", "max"),
        low=("adjusted_low", "min"), close=("adjusted_close", "last"),
        first_time=("event_time_utc", "first"), last_time=("event_time_utc", "last"),
    )
    previous_close = daily["close"].shift(1)
    daily["true_range"] = pd.concat([
        daily["high"] - daily["low"],
        (daily["high"] - previous_close).abs(),
        (daily["low"] - previous_close).abs(),
    ], axis=1).max(axis=1)
    daily["prior_atr20"] = daily["true_range"].shift(1).rolling(20, min_periods=20).mean()
    daily["session_move"] = daily["close"] - daily["open"]
    return daily


def _trade_outcome(bars: pd.DataFrame, direction: str, risk: float, target_r: float,
                   price_cost: float) -> dict[str, Any]:
    entry = float(bars.iloc[0]["adjusted_open"])
    sign = 1.0 if direction == "LONG" else -1.0
    stop, target = entry - sign * risk, entry + sign * target_r * risk
    exit_price, exit_reason, exit_time = float(bars.iloc[-1]["adjusted_close"]), "HORIZON", bars.iloc[-1]["event_time_utc"]
    gross_r = None
    mfe, mae = -math.inf, math.inf
    for row in bars.itertuples(index=False):
        open_, high, low = float(row.adjusted_open), float(row.adjusted_high), float(row.adjusted_low)
        favorable = (high - entry) / risk if direction == "LONG" else (entry - low) / risk
        adverse = (low - entry) / risk if direction == "LONG" else (entry - high) / risk
        mfe, mae = max(mfe, favorable), min(mae, adverse)
        adverse_gap = open_ <= stop if direction == "LONG" else open_ >= stop
        favorable_gap = open_ >= target if direction == "LONG" else open_ <= target
        stop_touched = low <= stop if direction == "LONG" else high >= stop
        target_touched = high >= target if direction == "LONG" else low <= target
        if adverse_gap:
            exit_price, exit_reason, exit_time = open_, "STOP_GAP", row.event_time_utc
            gross_r = sign * (open_ - entry) / risk
            break
        if favorable_gap:
            exit_price, exit_reason, exit_time, gross_r = target, "TARGET_GAP_CONSERVATIVE", row.event_time_utc, target_r
            break
        if stop_touched:
            exit_price, exit_reason, exit_time, gross_r = stop, "STOP", row.event_time_utc, -1.0
            break
        if target_touched:
            exit_price, exit_reason, exit_time, gross_r = target, "TARGET", row.event_time_utc, target_r
            break
    if gross_r is None:
        gross_r = sign * (exit_price - entry) / risk
    cost_r = price_cost / risk
    return {
        "entry": round(entry, 8), "stop": round(stop, 8), "target": round(target, 8),
        "exit_price": round(exit_price, 8), "exit_reason": exit_reason,
        "exit_time_utc": pd.Timestamp(exit_time).isoformat().replace("+00:00", "Z"),
        "gross_r": round(float(gross_r), 8), "cost_r": round(float(cost_r), 8),
        "net_r": round(float(gross_r - cost_r), 8), "mfe_r": round(float(mfe), 8),
        "mae_r": round(float(mae), 8),
    }


def build_events(bars: pd.DataFrame, oi_state: pd.DataFrame, campaign: dict[str, Any],
                 protocol: dict[str, Any]) -> list[dict[str, Any]]:
    daily = _daily_bars(bars)
    session_dates = list(daily.index)
    ordinal = {value: index for index, value in enumerate(session_dates)}
    oi = oi_state.copy().sort_values("entry_session_date")
    oi["prior_60_median_abs_change"] = oi["absolute_open_interest_change"].shift(1).rolling(60, min_periods=60).median()
    mapping = campaign["exact_specification"]["state_mapping"]
    target_r = float(campaign["exact_specification"]["target_r"])
    horizon = int(campaign["exact_specification"]["maximum_horizon_sessions"])
    price_cost = float(protocol["cost_model"]["round_trip_price_cost"])
    events, last_final_ordinal = [], -1
    for row in oi.itertuples(index=False):
        signal_date = pd.Timestamp(row.current_reference_time_utc).date()
        entry_date = row.entry_session_date
        if signal_date not in daily.index or entry_date not in ordinal:
            continue
        signal = daily.loc[signal_date]
        atr = float(signal["prior_atr20"])
        oi_baseline = float(row.prior_60_median_abs_change)
        price_move = float(signal["session_move"])
        if not math.isfinite(atr) or atr <= 0 or not math.isfinite(oi_baseline) or oi_baseline <= 0:
            continue
        if abs(price_move) < 0.5 * atr or abs(float(row.open_interest_change)) < 0.5 * oi_baseline:
            continue
        entry_ordinal = ordinal[entry_date]
        final_ordinal = entry_ordinal + horizon - 1
        if entry_ordinal <= last_final_ordinal or final_ordinal >= len(session_dates):
            continue
        outcome_dates = set(session_dates[entry_ordinal:final_ordinal + 1])
        outcome_bars = bars[bars["session_date"].isin(outcome_dates)].sort_values("event_time_utc")
        if outcome_bars.empty:
            continue
        price_direction = "UP" if price_move > 0 else "DOWN"
        oi_direction = "UP" if float(row.open_interest_change) > 0 else "DOWN"
        state = f"PRICE_{price_direction}_OI_{oi_direction}"
        direction = mapping[state]
        opposite = "SHORT" if direction == "LONG" else "LONG"
        price_only = "LONG" if price_move > 0 else "SHORT"
        primary = _trade_outcome(outcome_bars, direction, atr, target_r, price_cost)
        opposite_outcome = _trade_outcome(outcome_bars, opposite, atr, target_r, price_cost)
        price_only_outcome = _trade_outcome(outcome_bars, price_only, atr, target_r, price_cost)
        identity = f"{entry_date}|{signal_date}|{state}|{direction}"
        events.append({
            "event_id": hashlib.sha256(identity.encode()).hexdigest()[:24],
            "decision_time_utc": pd.Timestamp(row.entry_session_open_utc).isoformat().replace("+00:00", "Z"),
            "signal_session_date": str(signal_date), "entry_session_date": str(entry_date),
            "selected_symbol": row.selected_symbol, "state": state, "direction": direction,
            "session_move": round(price_move, 8), "prior_atr20": round(atr, 8),
            "price_move_atr": round(price_move / atr, 8),
            "open_interest_change": round(float(row.open_interest_change), 4),
            "prior_60_median_abs_oi_change": round(oi_baseline, 4),
            "oi_change_baseline_ratio": round(float(row.open_interest_change) / oi_baseline, 8),
            "open_interest_available_at_utc": pd.Timestamp(row.current_available_at_utc).isoformat().replace("+00:00", "Z"),
            "net_r": primary["net_r"], "gross_r": primary["gross_r"],
            "mfe_r": primary["mfe_r"], "mae_r": primary["mae_r"], "primary": primary,
            "opposite_direction_control": opposite_outcome,
            "price_only_continuation_control": price_only_outcome,
        })
        last_final_ordinal = final_ordinal
    return events


def _metrics(rows: list[dict[str, Any]], outcome_key: str | None = None) -> dict[str, Any]:
    def value(row: dict[str, Any]) -> float:
        return float(row[outcome_key]["net_r"] if outcome_key else row["net_r"])
    values = [value(row) for row in rows]
    months: dict[str, list[float]] = defaultdict(list)
    for row, net_r in zip(rows, values):
        months[row["decision_time_utc"][:7]].append(net_r)
    month_means = [statistics.fmean(item) for item in months.values()]
    equity = np.cumsum(values) if values else np.asarray([])
    running = np.maximum.accumulate(np.concatenate(([0.0], equity))) if values else np.asarray([0.0])
    drawdown = np.concatenate(([0.0], equity)) - running if values else np.asarray([0.0])
    return {
        "event_count": len(values), "calendar_month_count": len(months),
        "average_net_r": round(statistics.fmean(values), 8) if values else None,
        "median_net_r": round(statistics.median(values), 8) if values else None,
        "positive_net_r_rate": round(sum(item > 0 for item in values) / len(values), 8) if values else None,
        "worst_month_average_net_r": round(min(month_means), 8) if month_means else None,
        "total_net_r": round(sum(values), 8), "maximum_drawdown_r": round(float(drawdown.min()), 8),
    }


def _partition_summary(rows: list[dict[str, Any]], gates: dict[str, Any], seed: int) -> dict[str, Any]:
    primary = _metrics(rows)
    opposite = _metrics(rows, "opposite_direction_control")
    price_only = _metrics(rows, "price_only_continuation_control")
    primary["lift_over_opposite_direction_r"] = round((primary["average_net_r"] or 0) - (opposite["average_net_r"] or 0), 8) if rows else None
    primary["lift_over_price_only_continuation_r"] = round((primary["average_net_r"] or 0) - (price_only["average_net_r"] or 0), 8) if rows else None
    paired = np.asarray([row["net_r"] - max(row["opposite_direction_control"]["net_r"], row["price_only_continuation_control"]["net_r"]) for row in rows])
    primary["paired_sign_flip_p_value_descriptive"] = round(float(_sign_flip_p_value(paired, draws=20000, seed=seed)), 10) if len(paired) else None
    blocks = []
    if primary["event_count"] < int(gates["minimum_resolved_independent_treatment_episodes"]): blocks.append("INSUFFICIENT_EVENTS")
    if primary["calendar_month_count"] < int(gates["minimum_calendar_months"]): blocks.append("INSUFFICIENT_MONTHS")
    if primary["average_net_r"] is None or primary["average_net_r"] <= 0: blocks.append("AVERAGE_NET_R_NOT_POSITIVE")
    if primary["lift_over_opposite_direction_r"] is None or primary["lift_over_opposite_direction_r"] <= 0: blocks.append("NO_LIFT_OVER_OPPOSITE_DIRECTION")
    if primary["lift_over_price_only_continuation_r"] is None or primary["lift_over_price_only_continuation_r"] <= 0: blocks.append("NO_LIFT_OVER_PRICE_ONLY")
    return {"primary": primary, "opposite_direction_control": opposite,
            "price_only_continuation_control": price_only, "gate_blocks": blocks, "passes_locked_gates": not blocks}


def evaluate(root: Path, campaign_path: Path, protocol_path: Path) -> dict[str, Any]:
    campaign, protocol = load_protocol(root, campaign_path, protocol_path)
    continuous_root = root / "data/derived/databento_continuous/6E" / protocol["continuous_build_id"]
    oi_root = root / "data/derived/cme_open_interest_state/6E" / protocol["open_interest_state_build_id"]
    start = pd.Timestamp(campaign["population"]["development_start_utc"])
    sealed_start = pd.Timestamp(campaign["population"]["sealed_confirmation_start_utc"])
    end = pd.Timestamp(campaign["population"]["sealed_confirmation_end_utc"])
    bars = _load_bars(continuous_root / "continuous_bars_1m.parquet", start - pd.Timedelta(days=120), end + pd.Timedelta(days=5))
    oi = pd.read_parquet(oi_root / "causal_daily_open_interest_state.parquet")
    events = [
        row for row in build_events(bars, oi, campaign, protocol)
        if start <= pd.Timestamp(row["decision_time_utc"]) < end
    ]
    development = [row for row in events if start <= pd.Timestamp(row["decision_time_utc"]) < sealed_start]
    sealed = [row for row in events if sealed_start <= pd.Timestamp(row["decision_time_utc"]) < end]
    gates = campaign["review_gates"]
    partitions = {"development": _partition_summary(development, gates, 20261211),
                  "sealed_confirmation": _partition_summary(sealed, gates, 20261212)}
    eligible = all(value["passes_locked_gates"] for value in partitions.values())
    return {
        "schema": RESULT_SCHEMA, "campaign_id": campaign["campaign_id"],
        "protocol_id": protocol["protocol_id"],
        "status": "ELIGIBLE_FOR_HUMAN_APPROVAL_REVIEW" if eligible else "DO_NOT_APPROVE",
        "partitions": partitions,
        "quadrants_descriptive_only": {
            partition: {
                state: _metrics([row for row in rows if row["state"] == state])
                for state in sorted({row["state"] for row in events})
            }
            for partition, rows in {
                "development": development,
                "sealed_confirmation": sealed,
                "combined": events,
            }.items()
        },
        "event_count": len(events), "events": events,
        "authority": {"automatic_approval": False, "automatic_promotion": False, "paper_or_live_authority": False},
    }
