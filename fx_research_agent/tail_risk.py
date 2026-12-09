from __future__ import annotations

from collections import defaultdict
from typing import Any


def tail_risk_metrics(
    events: list[dict[str, Any]],
    key: str,
    *,
    minimum_events_per_month: int,
    rolling_event_window: int,
) -> dict[str, Any]:
    ordered = sorted(events, key=lambda event: str(event["decision_time_utc"]))
    values = [
        float(event[key]["net_r"])
        for event in ordered
        if event[key].get("net_r") is not None
    ]
    months: dict[str, list[float]] = defaultdict(list)
    for event in ordered:
        value = event[key].get("net_r")
        if value is not None:
            months[str(event["decision_time_utc"])[:7]].append(float(value))

    eligible = {
        month: month_values
        for month, month_values in months.items()
        if len(month_values) >= minimum_events_per_month
    }
    sparse = {
        month: month_values
        for month, month_values in months.items()
        if len(month_values) < minimum_events_per_month
    }
    eligible_averages = {
        month: sum(month_values) / len(month_values)
        for month, month_values in eligible.items()
    }
    worst_month = (
        min(eligible_averages, key=eligible_averages.get)
        if eligible_averages else None
    )
    rolling = [
        sum(values[index:index + rolling_event_window]) / rolling_event_window
        for index in range(len(values) - rolling_event_window + 1)
    ]
    return {
        "minimum_events_per_tail_month": minimum_events_per_month,
        "eligible_tail_month_count": len(eligible),
        "sparse_month_count": len(sparse),
        "sparse_month_event_count": sum(len(items) for items in sparse.values()),
        "worst_eligible_month": worst_month,
        "worst_eligible_month_event_count": (
            len(eligible[worst_month]) if worst_month else None
        ),
        "worst_eligible_month_average_net_r": (
            round(eligible_averages[worst_month], 6) if worst_month else None
        ),
        "rolling_event_window": rolling_event_window,
        "rolling_window_count": len(rolling),
        "worst_rolling_event_average_net_r": (
            round(min(rolling), 6) if rolling else None
        ),
    }


def tail_risk_gate(
    metrics: dict[str, Any],
    policy: dict[str, Any],
) -> dict[str, bool]:
    month_policy = policy["eligible_month_tail"]
    sequence_policy = policy["event_sequence_tail"]
    return {
        "minimum_eligible_tail_months": (
            int(metrics["eligible_tail_month_count"])
            >= int(month_policy["minimum_eligible_month_count"])
        ),
        "worst_eligible_month": (
            metrics["worst_eligible_month_average_net_r"] is not None
            and float(metrics["worst_eligible_month_average_net_r"])
            >= float(month_policy["minimum_worst_eligible_month_average_net_r"])
        ),
        "worst_rolling_event_window": (
            metrics["worst_rolling_event_average_net_r"] is not None
            and float(metrics["worst_rolling_event_average_net_r"])
            >= float(sequence_policy["minimum_worst_rolling_event_average_net_r"])
        ),
    }
