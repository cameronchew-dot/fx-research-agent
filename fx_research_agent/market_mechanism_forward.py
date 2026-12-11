from __future__ import annotations

import math
import statistics
from collections import defaultdict
from datetime import timedelta
from pathlib import Path
from typing import Any

from .asia_range_compression import (
    _atr14,
    _effective_evaluation_times,
    _iso,
    _latest_spread,
    _outcome,
    _parse_utc,
    _summary,
    load_market_rows,
)
from .campaign_reviews import latest_campaign_review


SPREAD_NORMALIZATION_SOURCE = "SEALED_SPREAD_NORMALIZATION_FORWARD_V1"
EUR_CROSS_BREADTH_SOURCE = "SEALED_EUR_CROSS_BREADTH_FORWARD_V1"
USD_MAJOR_BREADTH_SOURCE = "SEALED_USD_MAJOR_BREADTH_FORWARD_V1"
EUR_IDIOSYNCRATIC_RESIDUAL_SOURCE = "SEALED_EUR_IDIOSYNCRATIC_RESIDUAL_FORWARD_V1"
MARKET_MECHANISM_SOURCES = {
    SPREAD_NORMALIZATION_SOURCE,
    EUR_CROSS_BREADTH_SOURCE,
    USD_MAJOR_BREADTH_SOURCE,
    EUR_IDIOSYNCRATIC_RESIDUAL_SOURCE,
}


def _ordered_candles(rows: list[dict[str, Any]], evaluated_at_utc: str) -> list[dict[str, Any]]:
    evaluated_at = _parse_utc(evaluated_at_utc)
    return sorted(
        [
            row
            for row in rows
            if _parse_utc(row.get("candle_end_time_utc") or row["candle_time_utc"])
            <= evaluated_at
        ],
        key=lambda row: row["candle_time_utc"],
    )


def _spread_bar_medians(spreads: list[dict[str, Any]]) -> dict[str, float]:
    grouped: dict[str, list[float]] = defaultdict(list)
    for row in spreads:
        if row.get("tradeable") in (0, False):
            continue
        if str(row.get("pricing_status") or "OK") != "OK":
            continue
        stamp = _parse_utc(row["sample_time_utc"])
        start = stamp.replace(minute=(stamp.minute // 15) * 15, second=0, microsecond=0)
        grouped[_iso(start + timedelta(minutes=15))].append(float(row["spread_pips"]))
    return {key: float(statistics.median(values)) for key, values in grouped.items()}


def _finish(records: dict[str, list[dict[str, Any]]], campaign: dict[str, Any]) -> dict[str, Any]:
    labels = ["TREATMENT", "OPPOSITE_DIRECTION_SAME_EVENT", "ONE_BAR_DELAY_SAME_DIRECTION"]
    summaries = {label: _summary(records.get(label, [])) for label in labels}
    treatment_average = summaries["TREATMENT"]["average_net_r"]
    lifts = {
        label: (
            round(float(treatment_average) - float(summary["average_net_r"]), 6)
            if treatment_average is not None and summary["average_net_r"] is not None
            else None
        )
        for label, summary in summaries.items()
        if label != "TREATMENT"
    }
    minimum = int(campaign["review_gates"]["minimum_resolved_independent_treatment_episodes"])
    sample_gates_met = all(summary["priced_episode_count"] >= minimum for summary in summaries.values())
    success_gates_met = (
        sample_gates_met
        and treatment_average is not None
        and float(treatment_average) > 0
        and summaries["TREATMENT"]["median_net_r"] is not None
        and float(summaries["TREATMENT"]["median_net_r"]) >= 0
        and all(value is not None and value > 0 for value in lifts.values())
    )
    return {
        "records": dict(records),
        "summaries": summaries,
        "average_net_r_lift_over_controls": lifts,
        "sample_gates_met": sample_gates_met,
        "success_gates_met": success_gates_met,
        "gate_outcome": "PASS" if success_gates_met else "FAIL" if sample_gates_met else "PENDING",
        "review_status": "READY_FOR_HUMAN_REVIEW" if sample_gates_met else "ACCRUING_NO_CONCLUSION",
    }


def _append_paired_outcomes(
    records: dict[str, list[dict[str, Any]]],
    *,
    candles: list[dict[str, Any]],
    entry_index: int,
    direction: str,
    stop_distance: float,
    target_r: float,
    horizon: int,
    spread_pips: float,
    pip_size: float,
    event: dict[str, Any],
) -> bool:
    common = {
        "stop_distance": stop_distance,
        "target_r": target_r,
        "horizon": horizon,
        "spread_pips": spread_pips,
        "pip_size": pip_size,
    }
    treatment = _outcome(candles, entry_index, direction, **common)
    opposite = _outcome(
        candles,
        entry_index,
        "SHORT" if direction == "LONG" else "LONG",
        **common,
    )
    delayed = _outcome(candles, entry_index + 1, direction, **common)
    if treatment is None or opposite is None or delayed is None:
        return False
    records["TREATMENT"].append({**event, **treatment})
    records["OPPOSITE_DIRECTION_SAME_EVENT"].append({**event, **opposite})
    records["ONE_BAR_DELAY_SAME_DIRECTION"].append({**event, **delayed})
    return True


def evaluate_spread_normalization(
    market: dict[str, Any],
    campaign: dict[str, Any],
    *,
    approval_time_utc: str,
    evaluated_at_utc: str,
) -> dict[str, Any]:
    candles = _ordered_candles(market["candles"], evaluated_at_utc)
    spread_by_end = _spread_bar_medians(market["spreads"])
    specification = campaign["exact_specification"]
    population = campaign["population"]
    baseline_bars = int(specification["spread_shock"]["trailing_completed_m15_bars"])
    shock_multiple = float(specification["spread_shock"]["minimum_spread_multiple"])
    normalization_multiple = float(specification["normalization"]["maximum_spread_multiple"])
    body_atr_minimum = float(specification["spread_shock"]["minimum_body_atr_fraction"])
    pip_size = float(population["instrument_pip_size"])
    target_r = float(specification["target_r"])
    horizon = int(specification["maximum_horizon_m15_bars"])
    approval = _parse_utc(approval_time_utc)
    records: dict[str, list[dict[str, Any]]] = defaultdict(list)
    next_allowed = approval
    for shock_index in range(baseline_bars, len(candles) - 2):
        shock = candles[shock_index]
        normalization = candles[shock_index + 1]
        if (
            _parse_utc(normalization["candle_time_utc"])
            - _parse_utc(shock["candle_time_utc"])
            != timedelta(minutes=15)
            or _parse_utc(shock["candle_time_utc"])
            - _parse_utc(candles[shock_index - baseline_bars]["candle_time_utc"])
            != timedelta(minutes=15 * baseline_bars)
        ):
            continue
        shock_end = _parse_utc(shock.get("candle_end_time_utc") or shock["candle_time_utc"])
        decision_time = _parse_utc(
            normalization.get("candle_end_time_utc") or normalization["candle_time_utc"]
        )
        if shock_end <= approval or decision_time < next_allowed:
            continue
        prior_spreads = [
            spread_by_end.get(
                str(candles[index].get("candle_end_time_utc") or candles[index]["candle_time_utc"])
            )
            for index in range(shock_index - baseline_bars, shock_index)
        ]
        if any(value is None for value in prior_spreads):
            continue
        baseline = float(statistics.median(float(value) for value in prior_spreads if value is not None))
        shock_spread = spread_by_end.get(_iso(shock_end))
        normalized_spread = spread_by_end.get(_iso(decision_time))
        if baseline <= 0 or shock_spread is None or normalized_spread is None:
            continue
        if float(shock_spread) < shock_multiple * baseline:
            continue
        if float(normalized_spread) > normalization_multiple * baseline:
            continue
        atr = _atr14(candles, shock_index)
        body = float(shock["close"]) - float(shock["open"])
        if atr is None or abs(body) < body_atr_minimum * atr or body == 0:
            continue
        entry_index = shock_index + 2
        spread_pips = _latest_spread(market["spreads"], decision_time)
        if spread_pips is None:
            continue
        direction = "SHORT" if body > 0 else "LONG"
        stop_distance = max(
            float(specification["minimum_stop_pips"]) * pip_size,
            float(atr),
        )
        event = {
            "episode_id": f"{campaign['campaign_id']}:{_iso(decision_time)}",
            "decision_time_utc": _iso(decision_time),
            "shock_spread_multiple": round(float(shock_spread) / baseline, 6),
            "normalized_spread_multiple": round(float(normalized_spread) / baseline, 6),
            "shock_body_atr": round(abs(body) / atr, 6),
            "observed_spread_pips": round(float(spread_pips), 6),
        }
        if _append_paired_outcomes(
            records,
            candles=candles,
            entry_index=entry_index,
            direction=direction,
            stop_distance=stop_distance,
            target_r=target_r,
            horizon=horizon,
            spread_pips=float(spread_pips),
            pip_size=pip_size,
            event=event,
        ):
            next_allowed = decision_time + timedelta(minutes=15 * horizon)
    return _finish(records, campaign)


def _aligned_rows(
    markets: dict[str, dict[str, Any]],
    instruments: list[str],
    evaluated_at_utc: str,
) -> list[tuple[str, dict[str, dict[str, Any]]]]:
    by_instrument = {
        instrument: {
            str(row["candle_time_utc"]): row
            for row in _ordered_candles(markets[instrument]["candles"], evaluated_at_utc)
        }
        for instrument in instruments
    }
    common = set.intersection(*(set(values) for values in by_instrument.values()))
    return [
        (timestamp, {instrument: by_instrument[instrument][timestamp] for instrument in instruments})
        for timestamp in sorted(common)
    ]


def _log_return(rows: list[tuple[str, dict[str, dict[str, Any]]]], instrument: str, index: int, bars: int) -> float:
    return math.log(
        float(rows[index][1][instrument]["close"])
        / float(rows[index - bars][1][instrument]["close"])
    )


def evaluate_breadth(
    markets: dict[str, dict[str, Any]],
    campaign: dict[str, Any],
    *,
    approval_time_utc: str,
    evaluated_at_utc: str,
) -> dict[str, Any]:
    source = str(campaign["population"]["source"])
    instruments = [str(value) for value in campaign["instruments"]]
    aligned = _aligned_rows(markets, instruments, evaluated_at_utc)
    specification = campaign["exact_specification"]
    if source == EUR_IDIOSYNCRATIC_RESIDUAL_SOURCE:
        signal_specification = specification["residual"]
        return_bars = int(signal_specification["return_lookback_m15_bars"])
        baseline_bars = int(signal_specification["trailing_regression_observations"])
        lag_fraction = 0.0
    else:
        signal_specification = specification["breadth"]
        return_bars = int(signal_specification["return_lookback_m15_bars"])
        baseline_bars = int(signal_specification["trailing_scale_observations"])
        lag_fraction = float(signal_specification["eurusd_lag_scale_fraction"])
    eur_market = markets["EUR_USD"]
    eur_candles = _ordered_candles(eur_market["candles"], evaluated_at_utc)
    eur_index = {str(row["candle_time_utc"]): index for index, row in enumerate(eur_candles)}
    pip_size = float(campaign["population"]["instrument_pip_size"])
    target_r = float(specification["target_r"])
    horizon = int(specification["maximum_horizon_m15_bars"])
    approval = _parse_utc(approval_time_utc)
    records: dict[str, list[dict[str, Any]]] = defaultdict(list)
    next_allowed = approval
    previous_signal: str | None = None
    return_history: list[dict[str, float]] = []
    for index in range(return_bars, len(aligned)):
        timestamp, rows = aligned[index]
        if (
            _parse_utc(timestamp) - _parse_utc(aligned[index - 1][0])
            != timedelta(minutes=15)
        ):
            return_history = []
            previous_signal = None
        current = {
            instrument: _log_return(aligned, instrument, index, return_bars)
            for instrument in instruments
        }
        if len(return_history) < baseline_bars:
            return_history.append(current)
            continue
        history = return_history[-baseline_bars:]
        scales = {
            instrument: statistics.median(abs(value[instrument]) for value in history)
            for instrument in instruments
        }
        signal: str | None = None
        diagnostics: dict[str, Any] = {}
        if source == EUR_CROSS_BREADTH_SOURCE:
            synthetic_history = [
                {
                    "EUR_GBP": value["EUR_USD"] - value["GBP_USD"],
                    "EUR_JPY": value["EUR_USD"] + value["USD_JPY"],
                }
                for value in history
            ]
            eurgbp = current["EUR_USD"] - current["GBP_USD"]
            eurjpy = current["EUR_USD"] + current["USD_JPY"]
            eurgbp_scale = statistics.median(abs(value["EUR_GBP"]) for value in synthetic_history)
            eurjpy_scale = statistics.median(abs(value["EUR_JPY"]) for value in synthetic_history)
            eur_scale = scales["EUR_USD"]
            if eurgbp > eurgbp_scale and eurjpy > eurjpy_scale and current["EUR_USD"] <= lag_fraction * eur_scale:
                signal = "LONG"
            elif eurgbp < -eurgbp_scale and eurjpy < -eurjpy_scale and current["EUR_USD"] >= -lag_fraction * eur_scale:
                signal = "SHORT"
            diagnostics = {
                "synthetic_eurgbp_return": round(eurgbp, 8),
                "synthetic_eurjpy_return": round(eurjpy, 8),
            }
        elif source == USD_MAJOR_BREADTH_SOURCE:
            transformed = {
                "EUR_USD": -current["EUR_USD"],
                "GBP_USD": -current["GBP_USD"],
                "AUD_USD": -current["AUD_USD"],
                "USD_JPY": current["USD_JPY"],
            }
            ex_eur = ("GBP_USD", "AUD_USD", "USD_JPY")
            strong = all(transformed[value] > scales[value] for value in ex_eur)
            weak = all(transformed[value] < -scales[value] for value in ex_eur)
            eur_usd_scale = scales["EUR_USD"]
            if strong and transformed["EUR_USD"] <= lag_fraction * eur_usd_scale:
                signal = "SHORT"
            elif weak and transformed["EUR_USD"] >= -lag_fraction * eur_usd_scale:
                signal = "LONG"
            diagnostics = {
                "usd_breadth_direction": "STRONG" if strong else "WEAK" if weak else "MIXED",
                "agreeing_ex_eur_leg_count": sum(
                    transformed[value] > scales[value] if strong else transformed[value] < -scales[value]
                    for value in ex_eur
                ) if strong or weak else 0,
            }
        elif source == EUR_IDIOSYNCRATIC_RESIDUAL_SOURCE:
            factor_history = [
                statistics.mean(
                    (-value["GBP_USD"], -value["AUD_USD"], value["USD_JPY"])
                )
                for value in history
            ]
            eur_history = [-value["EUR_USD"] for value in history]
            factor_mean = statistics.mean(factor_history)
            eur_mean = statistics.mean(eur_history)
            variance = sum((value - factor_mean) ** 2 for value in factor_history)
            if variance <= 0:
                return_history.append(current)
                previous_signal = None
                continue
            beta = sum(
                (factor - factor_mean) * (eur - eur_mean)
                for factor, eur in zip(factor_history, eur_history)
            ) / variance
            intercept = eur_mean - beta * factor_mean
            residual_history = [
                eur - (intercept + beta * factor)
                for factor, eur in zip(factor_history, eur_history)
            ]
            residual_scale = statistics.median(abs(value) for value in residual_history)
            current_factor = statistics.mean(
                (-current["GBP_USD"], -current["AUD_USD"], current["USD_JPY"])
            )
            current_residual = -current["EUR_USD"] - (
                intercept + beta * current_factor
            )
            threshold = float(
                signal_specification["minimum_absolute_residual_mad_multiple"]
            ) * residual_scale
            if residual_scale > 0 and current_residual >= threshold:
                signal = "LONG"
            elif residual_scale > 0 and current_residual <= -threshold:
                signal = "SHORT"
            diagnostics = {
                "usd_factor_return": round(current_factor, 8),
                "eur_usd_direction_residual": round(current_residual, 8),
                "residual_scale": round(residual_scale, 8),
                "rolling_beta": round(beta, 6),
            }
        else:
            raise ValueError(f"unsupported breadth source: {source}")
        return_history.append(current)
        if signal is None:
            previous_signal = None
            continue
        decision_time = _parse_utc(
            rows["EUR_USD"].get("candle_end_time_utc")
            or rows["EUR_USD"]["candle_time_utc"]
        )
        if signal == previous_signal or decision_time <= approval or decision_time < next_allowed:
            previous_signal = signal
            continue
        previous_signal = signal
        entry_index = eur_index.get(_iso(decision_time))
        signal_index = eur_index.get(timestamp)
        if entry_index is None or signal_index is None:
            continue
        atr = _atr14(eur_candles, signal_index)
        spread_pips = _latest_spread(eur_market["spreads"], decision_time)
        if atr is None or spread_pips is None:
            continue
        stop_distance = max(float(specification["minimum_stop_pips"]) * pip_size, float(atr))
        event = {
            "episode_id": f"{campaign['campaign_id']}:{_iso(decision_time)}",
            "decision_time_utc": _iso(decision_time),
            "eurusd_return": round(current["EUR_USD"], 8),
            "observed_spread_pips": round(float(spread_pips), 6),
            **diagnostics,
        }
        if _append_paired_outcomes(
            records,
            candles=eur_candles,
            entry_index=entry_index,
            direction=signal,
            stop_distance=stop_distance,
            target_r=target_r,
            horizon=horizon,
            spread_pips=float(spread_pips),
            pip_size=pip_size,
            event=event,
        ):
            next_allowed = decision_time + timedelta(minutes=15 * horizon)
    return _finish(records, campaign)


def build_market_mechanism_evaluation(
    connection,
    campaign: dict[str, Any],
    experiment: dict[str, Any],
    market_inbox_dir: Path,
    *,
    evaluated_at_utc: str,
) -> dict[str, Any]:
    approval_time = str(experiment["approved_at_utc"])
    window_start = _iso(_parse_utc(approval_time) - timedelta(days=3))
    instruments = [str(value) for value in campaign.get("instruments") or [campaign["instrument"]]]
    markets = {
        instrument: load_market_rows(
            connection,
            market_inbox_dir,
            instrument,
            window_start_utc=window_start,
        )
        for instrument in instruments
    }
    snapshot_ends = [
        str(value["snapshot_end_utc"])
        for value in markets.values()
        if value.get("snapshot_end_utc")
    ]
    snapshot_end = min(snapshot_ends) if snapshot_ends else None
    effective_evaluation_time, evidence_cutoff = _effective_evaluation_times(
        approval_time,
        evaluated_at_utc,
        snapshot_end,
    )
    source = str(campaign["population"]["source"])
    if source == SPREAD_NORMALIZATION_SOURCE:
        result = evaluate_spread_normalization(
            markets["EUR_USD"],
            campaign,
            approval_time_utc=approval_time,
            evaluated_at_utc=effective_evaluation_time,
        )
    else:
        result = evaluate_breadth(
            markets,
            campaign,
            approval_time_utc=approval_time,
            evaluated_at_utc=effective_evaluation_time,
        )
    report = {
        "outcome_source": source,
        "treatment": result["summaries"]["TREATMENT"],
        "controls": {
            key: value
            for key, value in result["summaries"].items()
            if key != "TREATMENT"
        },
        "average_net_r_lift_over_controls": result["average_net_r_lift_over_controls"],
        "sample_gates_met": result["sample_gates_met"],
        "success_gates_met": result["success_gates_met"],
        "gate_outcome": result["gate_outcome"],
        "result_interpretation": result["review_status"],
    }
    manifest_ids = sorted(
        {
            manifest_id
            for market in markets.values()
            for manifest_id in market["manifest_ids"]
        }
    )
    treatment_count = result["summaries"]["TREATMENT"]["priced_episode_count"]
    return {
        "schema": "FX_RESEARCH_EXPERIMENT_EVALUATION_V1",
        "campaign_id": campaign["campaign_id"],
        "experiment_id": experiment["experiment_id"],
        "campaign_payload_hash": experiment["campaign_payload_hash"],
        "predeclared_at_utc": approval_time,
        "evaluated_at_utc": effective_evaluation_time,
        "evidence_cutoff_utc": evidence_cutoff,
        "confirmatory_cutover_policy": "NEW_CAMPAIGN_REQUIRED_AFTER_FORWARD_REVIEW",
        "campaign_review": latest_campaign_review(connection, campaign["campaign_id"]),
        "confirmatory_cutover_at_utc": None,
        "legacy_preapproval_evidence_excluded": True,
        "evidence_manifest_ids": [],
        "market_data_manifest_ids": manifest_ids,
        "eligible_candidate_count_before_episode_deduplication": treatment_count,
        "unique_episode_id_count": treatment_count,
        "independent_episode_count": treatment_count,
        "independence_policy": campaign["independence_unit"]["unit"],
        "outcome_sources_pooled": False,
        "source_reports": [report],
        "confirmatory_independent_episode_count": 0,
        "confirmatory_source_reports": [],
        "review_status": result["review_status"],
        "automatic_promotion_allowed": False,
        "downstream_authority": "NONE",
    }
