# Universal Family Markov + CME V2 Result

## Decision

`DEVELOPMENT_REJECTED`

The frozen V2 experiment tested whether completed M15 Markov state and completed
causal-continuous CME 6E context improved discrimination beyond family identity.
It did not pass the predeclared development gates. Confirmation remains sealed.

## Population

- 251,552 immutable priced rows entered canonicalization.
- 77,233 shortest-horizon canonical rows remained.
- 43,508 non-overlapping independent events remained.
- 31,289 M15 events joined to both causal Markov and CME context.
- 18,725 events trained the models.
- 6,264 events formed development validation.
- 6,251 confirmation events remain unopened.

## Development result

| Metric | Family baseline | Family + Markov + CME | Increment |
| --- | ---: | ---: | ---: |
| AUC | 0.528621 | 0.532899 | +0.004278 |
| Brier score | 0.237805 | 0.240787 | -0.002982 improvement |
| Top-quintile average net R | -0.205451R | -0.217234R | -0.011783R |

Only the minimum validation-size gate passed. The model missed the locked AUC,
Brier, and top-quintile net-R gates. The small ranking lift did not translate
to better calibration or economic selection.

## Interpretation

The earlier broad-context V1 failure was not simply caused by omitting Markov
or futures context. Adding causal Markov state and completed 6E volume/price
features still did not create useful cross-family selection edge under the
corrected independent-event methodology.

This rejects this exact universal M15 context specification. It does not prove
that CME context is useless for every mechanism, but any narrower follow-up
must be independently motivated and predeclared rather than mined from the
sealed confirmation population.

No strategy was activated, no lifecycle state changed, and no execution or
risk permission changed.
