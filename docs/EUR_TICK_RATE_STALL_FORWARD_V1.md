# EUR Tick-Rate Stall Forward V1

## Question

For a new independent objective-level failed-auction episode, does unusually
high OANDA quote activity without material net price progress identify a
reversal candidate with positive net R and better outcomes than other
first-ready contexts?

This is a context selector over the existing candidate universe, not a new raw
signal emitter and not centralized order flow or CVD.

## Outcome-blind threshold lock

The activity threshold was selected without reading any outcomes. Among 160
pre-cutover first-ready independent episode contexts:

- median activity was `0.8563895` quote updates/second;
- the empirical 80th percentile was `1.131042`;
- V1 freezes the rounded threshold at `1.13` updates/second.

The no-progress threshold remains the already frozen `0.25` pip absolute net
move from `EUR_AGENT_QUOTE_PRESSURE_SHADOW_CONTRACT_V1`.

## Forward cohort

- Cutover: `2026-12-10T03:58:45Z`.
- Evaluation unit: first ready quote-pressure context per new independent
  level episode.
- Treatment: activity at least `1.13` updates/second and absolute net move no
  more than `0.25` pip.
- Comparator: every other otherwise eligible first-ready context.
- Candidate family and trade geometry remain unchanged.
- All 160 threshold-selection contexts and their outcomes are excluded.

## Review

First review requires at least 20 resolved treatment episodes and 40 resolved
comparator episodes. The treatment must have positive average net R and
positive lift over the comparator. Positive-rate lift is secondary.

The campaign starts as `DRAFT`, adds no provider calls, is excluded from model
input, and has no execution or automatic-activation authority.
