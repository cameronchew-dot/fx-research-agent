# USD/JPY Tokyo-Fix Reversal V1 Result

## Decision

`DEVELOPMENT_REJECTED`

The exact Japanese bank TTM-window reversal failed development. Validation and
confirmation remain unopened.

## Population

- 4,867 Japanese bank business days were represented in USD/JPY history.
- 3,860 had complete synchronized inventory windows; 3,840 had causal trailing
  baselines.
- 1,167 exceeded the frozen displacement threshold.
- 565 also had elevated, directionally agreeing normalized 6J participation.
- 257 produced a completed post-window reversal confirmation.
- Development contained 74 independent events across 45 calendar months.
- 64 validation candidates were not scored and 60 confirmation candidates
  remain sealed.

## Development result

| Route | Events | Average net R | Median net R | Positive rate | Positive-month rate |
| --- | ---: | ---: | ---: | ---: | ---: |
| Post-fix reversal | 74 | -0.047409R | -0.170077R | 45.95% | 37.78% |
| Opposite direction | 74 | -0.124689R | -0.169778R | 44.59% | 51.11% |
| One-hour delay | 74 | -0.011694R | -0.084935R | 47.30% | 40.00% |

The reversal route was less negative than trading in the pre-fix direction,
but the difference was below the required control lift. Waiting one hour was
better than immediate entry. The treatment also failed average, median,
positive-month, eligible-tail-month, worst-month, and rolling-loss-cluster
gates. Its worst eligible month averaged `-1.179458R`, and its worst rolling
six-event window averaged `-0.906841R`.

## Interpretation

The 09:55 JST TTM window is real, and the exact reversal definition had enough
development observations to be meaningfully tested. It did not show positive
net expectancy or a timing advantage. This is therefore a substantive
rejection of V1, not merely a sample-size rejection.

No thresholds or geometry were changed after the result. Validation outcomes
were never scored, confirmation remained sealed, and no strategy, lifecycle,
risk, paper, or live state changed.
