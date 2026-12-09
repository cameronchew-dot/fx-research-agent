# EUR Spot–6E Dislocation Repair V1

## Question

When centralized Euro FX futures make a high-participation move that materially
outruns EUR/USD spot, does spot subsequently catch up in the futures direction?

## Frozen signal

- Use completed EUR/USD and causally stitched 6E M15 bars.
- Compare two-bar log returns and define the residual as 6E return minus spot
  return.
- Standardize residuals against the prior 40 observations from the same New
  York local quarter-hour using median and median absolute deviation.
- Require absolute residual at least `0.03%`, absolute robust z-score at least
  `2.5`, and absolute 6E return at least `0.02%`.
- Require the 6E return to agree with the residual direction and 6E volume to
  be at least `1.25x` its prior same-slot median.
- Exclude windows touching a declared CME roll session.
- Positive residual implies long EUR/USD; negative residual implies short.
- Keep the first event, then skip the eight-bar primary horizon.

## Frozen execution and controls

- Enter at the next M15 open.
- Stop at the larger of six pips or one ATR14; target `1.5R`.
- Exit after eight M15 bars if neither stop nor target is reached.
- Charge 1.9 pips round trip and resolve same-bar ties stop-first.
- Compare with the opposite direction and a one-M15 delayed entry.

## Sequential evidence

- Development: 2022-02-02 through 2024-03-31.
- Validation: 2024-04-01 through 2026-03-31, opened only if every development
  and universal V2 tail gate passes.
- Confirmation: 2026-04-01 onward, sealed unless validation passes.

The exact contract is `config/eur_spot_6e_dislocation_repair_v1.json`. The
study is research only and cannot alter lifecycle or execution state.
