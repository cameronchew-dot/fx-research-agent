# EUR Bond-Spread Catch-Up V1 Result

## Decision

`DEVELOPMENT_REJECTED`

V1 is a strong development near-miss, but it is not eligible for validation,
confirmation, lifecycle promotion, or execution under its frozen contract.

## Development result

| Measure | Treatment | Opposite control | One-hour delay |
| --- | ---: | ---: | ---: |
| Independent events | 156 | 156 | 156 |
| Average net R | +0.121546 | -0.280575 | -0.020686 |
| Median net R | +0.135434 | -1.076057 | -0.609047 |
| Positive-net-R rate | 51.92% | 33.33% | 44.23% |
| Positive-month rate | 57.69% | 30.77% | 46.15% |
| Calendar months | 52 | 52 | 52 |
| Worst monthly average | -1.158333R | -1.158333R | -1.158333R |

The treatment beat the opposite-direction control by `+0.402121R` per event
and the one-hour-delay control by `+0.142232R` per event. Its positive median
and sharp deterioration after waiting one hour are consistent with the
predeclared lead/lag mechanism rather than a generic bond-context effect.

## Gate result

Passed eight of nine gates:

- minimum 60 events;
- minimum `+0.10R` average;
- positive median;
- minimum 45% positive-net-R rate;
- minimum 55% positive-month rate;
- maximum top-5% positive-tail contribution;
- at least `+0.10R` edge over the opposite control;
- at least `+0.10R` edge over the delayed-entry control.

Failed:

- worst monthly average of at least `-0.35R`.

The failing month was September 2014. It contained exactly one event, and that
event stopped at `-1.158333R` net after costs. The failure is therefore not a
multi-trade loss cluster, but the frozen gate applies regardless of monthly
sample size and cannot be relaxed after seeing the result.

## Population and sealing

- synchronized complete H1 bars: 57,480;
- differential-shock bars: 4,486;
- bars also satisfying the spot-lag condition: 595;
- independent candidates across all partitions: 539;
- development candidates scored: 156;
- validation candidates identified but not scored: 225;
- confirmation candidates identified but not scored: 158.

Validation outcomes were never calculated because development did not clear
all gates. Confirmation outcomes were also never calculated; only the sealed
candidate-ID hash was retained.

## Interpretation

This is materially stronger than the previously rejected broad same-candle
bond-context study. The evidence supports continued research on the economic
mechanism, but not retroactive approval of V1. Any successor must be registered
as a new specification before outcomes are inspected. A defensible next step
is a project-wide review of whether monthly tail gates should require a minimum
number of events or use a predeclared rolling-event tail measure; changing that
rule only for this signal would be post-selection bias.
