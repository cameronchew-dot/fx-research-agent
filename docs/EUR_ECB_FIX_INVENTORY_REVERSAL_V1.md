# EUR ECB-Fix Inventory Reversal V1

## Question

Does a large, high-participation EUR/USD move into the ECB reference-rate
determination window reverse once that window has passed?

The ECB states that its daily euro reference-rate concertation normally occurs
around 14:10–14:15 Central European time and that the rates are published later
around 16:00. V1 tests the determination window, not the publication time.

Official methodology:
<https://www.ecb.europa.eu/stats/pdf/exchange/Frameworkfortheeuroforeignexchangereferencerates.en.pdf>

## Frozen signal

- Use completed M5 EUR/USD and causal 6E data in `Europe/Brussels` local time.
- Measure displacement from 12:30 to 14:10.
- Require at least 10 pips and at least `1.5x` the prior 20-day median absolute
  displacement.
- Require pre-fix 6E volume at least `1.25x` its prior 20-day median and 6E
  direction agreement; exclude roll-session windows.
- Between 14:10 and 14:40, require a completed opposing M5 body of at least two
  pips that retraces at least 20% of the pre-fix displacement.
- Admit at most one event per ECB working day.

## Frozen execution and controls

- Enter at the next M5 open opposite the pre-fix move.
- Stop one pip beyond the pre-fix extreme, with a six-pip minimum.
- Target `1.5R`, allow 24 M5 bars, charge 1.9 pips round trip, and resolve
  same-bar ties stop-first.
- Compare against the opposite direction and a 30-minute delayed entry.

## Sequential evidence

- Development: 2022-02-02 through 2024-03-31.
- Validation: 2024-04-01 through 2026-03-31, opened only if every development
  and universal V2 tail gate passes.
- Confirmation: 2026-04-01 onward, sealed unless validation passes.

The exact contract is `config/eur_ecb_fix_inventory_reversal_v1.json`. This
study is research only and cannot alter lifecycle or execution state.
