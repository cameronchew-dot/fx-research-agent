# EUR ECB-Fix Inventory Reversal V1 Result

## Decision

`DEVELOPMENT_REJECTED`

The exact V1 ECB determination-window reversal is closed without validation,
confirmation, lifecycle promotion, or execution authority.

## Development result

| Measure | Treatment | Opposite control | 30-minute delay |
| --- | ---: | ---: | ---: |
| Independent events | 33 | 33 | 33 |
| Average net R | -0.286316 | -0.100815 | -0.118952 |
| Median net R | -1.084821 | -0.457895 | -1.050667 |
| Positive-net-R rate | 36.36% | 45.45% | 42.42% |
| Positive-month rate | 40.00% | 45.00% | 45.00% |
| Calendar months | 20 | 20 | 20 |

Treatment underperformed both controls. It also failed the rolling six-event
tail gate at `-1.153606R` and its worst eligible month contained four events
averaging `-1.118106R`. This is broad weakness rather than a sparse-month gate
artifact.

## Trigger funnel

- complete pre-fix windows: 1,181;
- large displacement days: 331;
- days with elevated, directionally agreeing 6E participation: 162;
- confirmed post-window reversals: 82 across all partitions;
- development events: 33.

The setup occurred, but not at the initially estimated cadence and not with
positive development expectancy.

## Sequential integrity

The 38 validation candidates and 11 confirmation candidates were identified by
timestamp only. Their outcomes were never calculated because development
failed. No downstream state changed.

## Interpretation

The official ECB reference-rate determination window is real, but this exact
inventory-reversal expression did not monetize it. V1 does not authorize
reversing the direction, weakening displacement or participation thresholds,
or adopting the less-negative controls as strategies.
