# EUR 6E Absorption Prior-Day Reversal V1 Result

## Decision

`DEVELOPMENT_REJECTED`

The exact predeclared setup is not eligible for validation, confirmation,
lifecycle promotion, or execution.

## Development result

| Measure | Treatment | Opposite control | One-bar delay |
| --- | ---: | ---: | ---: |
| Events | 2 | 2 | 2 |
| Average net R | +1.200 | -1.300 | +1.200 |
| Median net R | +1.200 | -1.300 | +1.200 |
| Positive-net-R rate | 100% | 0% | 100% |
| Positive-month rate | 100% | 0% | 100% |
| Worst monthly average | +1.200R | -1.300R | +1.200R |

The treatment separated from the opposite-direction control, but two events
cannot establish a repeatable effect. More importantly, delaying entry by one
complete M15 bar produced the identical average result, so the predeclared
timing claim did not add evidence.

## Gate result

Failed:

- minimum 60 development events;
- at least `+0.10R` average lift over the one-bar delayed control.

Passed numerically but not inferentially useful at this sample size:

- average and median net R;
- positive trade and month rates;
- worst-month and tail-contribution limits;
- edge over the opposite-direction control.

## Sequential integrity

The implementation was corrected before this result was saved so trigger
discovery and outcome scoring are separate operations. Because development
failed, validation outcomes were never scored. Confirmation outcomes were also
never scored; only the sealed candidate-ID hash was retained.

Across the full trigger scan, 6 candidates existed: 2 in development, 4 in the
unopened validation period, and none in the sealed confirmation period. The
validation count is a trigger count only, not a performance result.

## Interpretation

This is an honest rejection of the exact V1 definition, not evidence that all
forms of futures absorption are ineffective. The conjunction of `1.75x`
same-slot volume, no more than `0.85x` same-slot true range, and a failed
prior-day extreme test was much rarer than the catalog cadence estimate. Any
future absorption study must be a materially new, independently predeclared
mechanism. V1 thresholds must not be loosened after seeing this result.
