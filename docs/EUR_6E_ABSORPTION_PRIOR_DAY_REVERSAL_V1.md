# EUR 6E Absorption Prior-Day Reversal V1

## Question

Does unusually high centralized Euro FX futures participation with unusually
low price progress identify a failed EUR/USD auction at a prior trading-day
extreme that subsequently reverses after realistic costs?

## Frozen signal

- Use only completed M15 EUR/USD spot and causally stitched CME 6E bars.
- Define the FX trading day at 17:00 America/New_York.
- Require at least 80 complete M15 bars in the prior trading day.
- Compare each 6E bar with the prior 20 active observations from the same New
  York local quarter-hour.
- Require 6E volume at least `1.75x` its same-slot median and true range no more
  than `0.85x` its same-slot median.
- A prior-day-high setup must test the high, close back below it, show an
  upward 6E auction, and close in the lower half of the 6E bar. The prior-day
  low is the exact converse.
- Admit only the first setup per trading-day level side and do not overlap the
  primary holding horizon.

## Frozen execution and controls

- Enter at the next spot M15 open, opposite the failed test.
- Place the stop one pip beyond the signal extreme, with a five-pip minimum.
- Target `1.5R`, allow 16 M15 bars, charge 1.5 pips round trip, and resolve
  same-bar stop/target ties stop-first.
- Compare with the opposite direction at the same entry/risk and a one-bar
  delayed entry in the treatment direction.

## Sequential evidence

- Development: 2022-02-02 through 2023-12-31.
- Validation: 2024-01-01 through 2025-12-31, opened only if every development
  gate passes.
- Confirmation: 2026 onward, sealed unless every validation gate passes.

The exact thresholds and gates live in
`config/eur_6e_absorption_prior_day_reversal_v1.json`. This study is research
only and cannot alter lifecycle or execution state.
