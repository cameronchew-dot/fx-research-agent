# EUR Bond-Spread Catch-Up V2 Result

## Decision

`VALIDATION_REJECTED`

The bond-spread catch-up hypothesis is closed without confirmation, lifecycle
promotion, or execution authority.

## Why V2 existed

V1 development passed eight of nine gates but was rejected because one stopped
trade was the only event in its worst month. A universal tail-policy review
replaced that unstable hard-month rule for future specifications with:

- hard monthly tails only for months containing at least three events;
- a minimum of 12 eligible tail months;
- a worst eligible-month average of at least `-0.75R`;
- a worst rolling six-event average of at least `-0.75R`.

The V1 signal, direction, geometry, costs, and controls were unchanged. V1
development was design evidence only. The untouched 2019–2022 partition was
opened once as V2 validation.

## Validation result

| Measure | Treatment | Opposite control | One-hour delay |
| --- | ---: | ---: | ---: |
| Events | 225 | 225 | 225 |
| Average net R | -0.282782 | +0.089457 | -0.212931 |
| Median net R | -1.067892 | +0.075000 | -1.038940 |
| Positive-net-R rate | 32.44% | 50.67% | 37.33% |
| Positive-month rate | 31.25% | 52.08% | 45.83% |
| Calendar months | 48 | 48 | 48 |

Treatment failed expectancy, median, positive-trade, positive-month, both
control-edge, worst eligible-month, and rolling-event-tail gates. Its worst
eligible month contained four events and averaged `-1.158029R`; its worst
rolling six-event window averaged `-1.158131R`.

## Interpretation

The development effect did not merely miss on a sparse-month technicality. It
reversed in a larger untouched sample, and the predeclared direction performed
substantially worse than its opposite control. That is decisive validation
decay, so no threshold, direction, horizon, or gate should be retuned around
this result.

## Sealing

The 158 candidates in 2023 onward remain sealed. Their outcomes were not
calculated because validation failed. Opening them would add no legitimate
evidence to a rejected hypothesis.
