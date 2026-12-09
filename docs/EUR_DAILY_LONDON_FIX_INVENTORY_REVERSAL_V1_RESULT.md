# EUR/USD Daily London-Fix Inventory Reversal V1 Result

## Decision

`DEVELOPMENT_REJECTED`

The frozen study found directional evidence consistent with post-fix reversal,
but it failed four predeclared development gates. Validation and confirmation
remain sealed.

## Development population

- 56 independent treatment events across 21 calendar months.
- 67 later validation events exist but were not evaluated.
- 25 events in 2026 remain sealed confirmation evidence.

## Results

| Route | Average net R | Median net R | Positive rate | Positive-month rate | Worst month |
| --- | ---: | ---: | ---: | ---: | ---: |
| Treatment reversal | +0.085445R | +0.105168R | 55.36% | 57.14% | -1.164835R |
| Opposite direction | -0.142392R | -0.293248R | 39.29% | 38.10% | -1.164835R |
| 30-minute delay | +0.097030R | +0.043018R | 51.79% | 57.14% | -1.164835R |

The treatment beat the opposite-direction control by `0.227837R`, supporting
the direction of the proposed reversal mechanism. It did not beat the delayed
entry: the delay was better by `0.011585R`. It also missed the 60-event gate,
the +0.10R average gate, and the -0.35R worst-month gate.

## Interpretation

This is a near-miss, not an approved signal. The positive mean, median, hit
rate, and opposite-direction separation make daily fix reversal more promising
than the rejected universal context overlays. But the weak timing advantage and
large monthly tail indicate that this exact entry and risk expression is not
robust enough to advance.

No thresholds or geometry will be changed after this result. A future study
would require an independently motivated new specification and new version;
the unopened validation and confirmation periods cannot be mined to design it.

No strategy, lifecycle, risk, or execution state changed.
