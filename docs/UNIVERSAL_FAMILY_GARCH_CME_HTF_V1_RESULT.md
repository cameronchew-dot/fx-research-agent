# Universal Family GARCH + CME HTF V1.1 Result

## Decision

`DEVELOPMENT_REJECTED`

The corrected, frozen V1.1 experiment tested whether causal walk-forward GARCH
state and completed trailing-window CME 6E context improved discrimination
beyond H4/daily family identity. It failed every predeclared edge gate.
Confirmation remains sealed.

## Implementation audit

The original V1 execution was invalidated before interpretation because its
closed-market handling retained only 267 of 2,012 eligible events and one of
eight families. V1.1 changed only that handling: empty closed-market windows
were skipped while still requiring 20 prior active completed CME windows.
Features, split, model, seed, thresholds, and confirmation policy did not
change.

V1.1 joined 1,963 events. Seven families cleared the 30-event family minimum;
the seven-event COT family was excluded. The chronological split contained
1,169 training events, 392 validation events, and 395 sealed confirmation
events.

## Development result

| Metric | Family baseline | Family + GARCH + CME | Increment |
| --- | ---: | ---: | ---: |
| AUC | 0.531443 | 0.462865 | -0.068578 |
| Brier score | 0.245841 | 0.261663 | -0.015822 improvement |
| Top-quintile average net R | +0.060667R | -0.098359R | -0.159026R |

Only the minimum validation-size gate passed. The context model made ranking,
calibration, and economic selection materially worse.

## Interpretation

The broad HTF family universe does not benefit from this exact universal GARCH
and CME context overlay. Together with the rejected M15 Markov + CME study,
this closes the current universal retrospective context expansion. Further
work should require a new mechanism-specific economic hypothesis or genuinely
fresh forward evidence, not another broad combination of the same context
fields.

No confirmation outcomes were read. No strategy, lifecycle, risk, or execution
state changed.
