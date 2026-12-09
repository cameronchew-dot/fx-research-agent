# Universal Family GARCH + CME HTF V1

This is the separately predeclared HTF follow-up identified by the outcome-
blind V2 coverage audit. It is frozen before any HTF outcome run.

## Primary question

Does causal walk-forward GARCH volatility state plus completed CME 6E context
improve discrimination beyond H4/daily family identity?

## Locked population and features

- Only canonical, non-overlapping H4 and daily EUR/USD family events.
- GARCH features are the state, past-only percentile bucket, and persistence
  bucket available at the decision timestamp.
- CME features use the trailing completed four-hour or 24-hour window ending at
  the decision timestamp, compared with 20 preceding windows.
- CME direction, range, volume, close location, three-window trend, and roll
  state are fixed before outcomes are read.
- HMM, Markov, and quote-pressure inputs are excluded.

The split is per-family chronological 60/20/20. Development requires at least
350 validation events, +0.02 AUC over the family baseline, +0.002 Brier
improvement, and +0.03R top-quintile average-net-R improvement. Confirmation
remains sealed unless all four gates pass.

The study is research-only and cannot alter strategy, lifecycle, risk, or
execution state.

## V1 implementation invalidation

The first execution retained only 267 of 2,012 coverage-eligible events and one
of eight families because empty closed-market weekend windows invalidated an
otherwise complete baseline. That output is implementation-invalid and is not
an accepted rejection or survivor result.

V1.1 changes only this gap rule: closed-market windows are skipped, while each
event must still have 20 prior active completed CME windows. Features, splits,
thresholds, seed, and confirmation policy are unchanged. V1.1 was frozen before
the corrected run.
