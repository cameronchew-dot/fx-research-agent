# Universal Family Context V2 Coverage

The outcome-blind coverage gate was run before any V2 outcomes were inspected.

## Coverage decision

| Cohort | Independent events | Families | Decision |
| --- | ---: | ---: | --- |
| M15 Markov + causal continuous CME 6E | 31,360 | 38 | Eligible |
| H4/D GARCH + causal continuous CME 6E | 2,012 | 8 | Eligible for a separate predeclaration |
| Quote pressure + Markov + CME overlap | 0 | 0 | Blocked |

The quote-pressure source itself covers only 20 independent events from one
family, so it is not being stretched into a retrospective result. The existing
HMM implementation uses full-sequence standardization, clustering, and Viterbi
decoding and is excluded because it is not point-in-time for this purpose.

The bot now emits an immutable outcome-free feature stream with 24,968 causal
M15 Markov states, 7,098 H4 GARCH states, and 1,238 daily GARCH states. Every row
is timestamped by when the source candle was complete and knowable.

The primary V2 test is the M15 Markov + CME cohort. GARCH remains a separately
eligible HTF follow-up, preventing the primary result from selecting among
context sources after seeing outcomes.
