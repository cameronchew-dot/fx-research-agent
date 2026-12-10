# Four Forward Mechanism Campaigns — 2026-12-10

Four distinct research-only campaigns were frozen together. None has broker,
order, model-input, or automatic-promotion authority.

## MIC-10: spread-shock normalization reversal

- Detect a completed directional M15 candle whose median spread is at least
  `2.0x` the median of the prior 96 completed M15 spread bars.
- Require candle body size of at least `0.25 ATR14`.
- Require spread to normalize to at most `1.25x` baseline on the immediately
  following completed M15 bar.
- Fade the shock direction at the next M15 open with a one-ATR/minimum-three-pip
  stop, `1.5R` target, and eight-bar horizon.
- Locked controls: continuation at the same entry and reversal delayed one bar.

This is not the existing high-spread degradation campaign. The old campaign
asks whether high spread harms failed-auction outcomes; this campaign waits for
normalization and then tests a separately timed reversal signal.

## MIC-11: failed auction after a liquidity vacuum

The treatment is the first-ready timestamp-valid quote context in a new
objective-level failed-auction episode satisfying all three locked conditions:

- no more than 70 quote samples;
- at least 1.0 pip absolute net displacement;
- at least 0.13 absolute directional path efficiency.

The thresholds came from 160 pre-cutover independent contexts without reading
their outcomes. Those contexts are excluded from scored evidence. The source
trade geometry and rule-baseline counterfactual outcomes remain unchanged.

## XAS-06: synthetic EUR-cross breadth catch-up

Use synchronized completed M15 candles to compute:

- synthetic EUR/GBP return = EUR/USD return minus GBP/USD return;
- synthetic EUR/JPY return = EUR/USD return plus USD/JPY return.

Both synthetic crosses must agree beyond their own trailing 96-observation
median absolute four-bar moves while EUR/USD remains opposite or below half its
own trailing scale. The signal trades EUR/USD catch-up at the next M15 open.
The derived crosses are explicitly synthetic and are not represented as direct
venue observations.

## XAS-07: ex-EUR dollar-major breadth catch-up

Normalize GBP/USD and AUD/USD inversely to USD direction and USD/JPY directly.
All three ex-EUR legs must agree beyond their own trailing median absolute
four-bar moves while EUR/USD lags. Trade EUR/USD in the implied catch-up
direction at the next M15 open.

Both breadth campaigns use one-ATR/minimum-three-pip stops, `1.5R` targets,
16-bar horizons, first-state-transition entries, non-overlapping outcomes, and
locked reverse-direction and one-bar-delay controls.

## Governance

- All four begin as immutable `DRAFT` campaigns.
- Preapproval market events do not count.
- Threshold and geometry sweeps are prohibited.
- MIC-10 and both breadth campaigns require 30 resolved independent treatment
  episodes before review.
- MIC-11 requires 20 treatment and 40 comparator episodes.
- Review is not promotion. Any downstream use requires a separate decision.
