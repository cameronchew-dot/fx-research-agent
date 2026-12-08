# Universal Family Meta-Label V1

Date: 2026-12-08

## Question

Can shared point-in-time context separate winning from losing EUR/USD family
events better than knowing the family/setup identity alone?

## Locked Method

- Source: immutable `EUR_FAMILY_META_LABEL_EVIDENCE_V1` export from EUR bot
  commit `84692f5920e6aa6993370ec1b8773fa4fe075066`.
- Population: 251,552 priced, non-control candidate rows from 50 families.
- One label per family/setup event: shortest available stored horizon.
- Independent-event rule: overlapping modeled holds are excluded within each
  exact family, setup, timeframe, direction, and horizon stream.
- Per-family chronological split: 60% train, 20% validation, 20% sealed
  confirmation.
- Primary label: `net_r_close > 0`.
- Models: family/setup baseline, shared context only, and family plus context.
- Context diagnostics are centered within family on validation and use
  Benjamini-Hochberg false-discovery correction.

## Population Reduction

| Stage | Rows |
|---|---:|
| Raw non-control priced outcomes | 251,552 |
| Canonical family/setup events | 77,233 |
| Independent non-overlapping events | 43,508 |
| Train | 26,049 |
| Validation | 8,713 |
| Sealed confirmation | 8,690 |

Forty-seven families met the 30-independent-event minimum. Three sparse
families were excluded: COT extreme fade, Friday close fade, and turn-of-month
fade.

## Development Result

| Model | AUC | Brier | Top-quintile avg net R |
|---|---:|---:|---:|
| Family/setup baseline | 0.542 | 0.241 | -0.050R |
| Shared context only | 0.524 | 0.247 | -0.170R |
| Family plus context | 0.533 | 0.247 | -0.166R |

The combined model lost 0.008 AUC, worsened Brier by 0.0065, and reduced
top-quintile net R by 0.117R relative to the family/setup baseline. It failed
all three incremental-information gates. The confirmation slice remains
sealed and was not evaluated.

The corrected within-family diagnostic tested 131 context tokens. Zero
positive and zero negative contexts survived 5% FDR. The strongest descriptive
positive clue, distance within 10 pips of the nearest tracked level, had
`q=0.478` and is not evidence of a usable filter.

## Decision

`UNIVERSAL_FAMILY_META_LABEL_V1` is development-rejected. The broad shared
context fields currently available in candidate evidence do not add reliable
winner/loser discrimination across the family universe.

This does not prove that all context is useless. It specifically rejects this
frozen additive feature set and canonical shortest-horizon label. Historical
Markov, HMM, GARCH, quote-pressure, and futures microstructure context were not
available with complete point-in-time coverage in this export and must not be
silently backfilled into the rejected study. Any such extension requires a new
predeclared evidence version and experiment ID.

The report is research-only. It changed no lifecycle, selector, paper, live,
risk, or execution state.
