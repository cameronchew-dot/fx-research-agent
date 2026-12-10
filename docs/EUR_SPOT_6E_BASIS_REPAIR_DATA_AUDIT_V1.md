# EUR Spot–6E Basis Repair Data Audit V1

## Decision

`BLOCKED_MISSING_CAUSAL_CARRY_AND_TWO_LEG_EXECUTION_DATA`

`MIC-06` is not ready for a defensible outcome study. No campaign was created
and no outcomes were inspected.

## Why raw basis is not enough

FX futures basis is futures price minus spot price. Its fair level depends on
the short-term interest-rate differential and time to contract expiration.
The basis naturally decays toward zero as expiration approaches. A raw price
gap therefore combines carry, expiry decay, venue effects, and any temporary
dislocation the hypothesis is trying to isolate.

Primary reference: CME Group, "The Importance of FX Futures Pricing and
Basis."

A causal rolling average can describe recent basis, but it cannot be labeled a
carry-adjusted fair value. Doing so would risk treating predictable carry drift
or contract transitions as mean-reversion signals.

## Available evidence

- Completed EUR/USD M15 spot candles.
- Raw source-contract 6E prices and selected symbols.
- Point-in-time contract definitions including expiration.
- Causal selected-contract roll schedule and roll-session flags.

These inputs are sufficient to identify the traded contract and exclude roll
contamination. They are not sufficient to value the basis or model a tradable
two-leg repair.

## Missing evidence

- Timestamp-valid matched-maturity EUR and USD short-rate curves, or observed
  historical forward points, for theoretical fair-basis calculation.
- Synchronized executable spot bid/ask and 6E bid/ask quotes for both entry and
  exit.
- A defensible two-leg transaction-cost and slippage series.

The existing policy-rate and monthly macro panels are not substitutes for
matched-maturity intraday carry inputs.

## Rejected shortcuts

- Raw futures-minus-spot thresholds without carry adjustment.
- Calling a rolling median a theoretical fair basis.
- Scoring only EUR/USD or only 6E and calling it a basis trade.
- Computing pair returns from mids while omitting one leg's spread and costs.

## Unblock condition

Provide either point-in-time matched-maturity EUR/USD curves or observed
historical forward points, plus synchronized executable quotes for both legs.
Only then should one exact carry residual, entry rule, pair geometry, and cost
model be frozen before outcomes are examined.

The machine-readable audit is
`config/eur_spot_6e_basis_repair_data_audit_v1.json`.
