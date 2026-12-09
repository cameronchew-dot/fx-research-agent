# EUR Spot–6E Dislocation Repair V1 Result

## Decision

`DEVELOPMENT_REJECTED`

The exact V1 futures-leads-spot mechanism is closed without validation,
confirmation, lifecycle promotion, or execution authority.

## Development result

| Measure | Treatment | Opposite control | One-M15 delay |
| --- | ---: | ---: | ---: |
| Independent events | 14 | 14 | 14 |
| Average net R | -0.307680 | -0.420217 | -0.009752 |
| Median net R | -0.985117 | -1.155690 | -0.411213 |
| Positive-net-R rate | 35.71% | 35.71% | 42.86% |
| Positive-month rate | 30.00% | 30.00% | 40.00% |
| Calendar months | 10 | 10 | 10 |

Treatment was less negative than the opposite direction, but it was far below
the frozen expectancy and frequency requirements. The one-bar delayed control
improved average performance by approximately `0.298R`, contradicting the
claim that spot repairs the futures dislocation immediately.

## Trigger funnel

- synchronized complete M15 bars: 109,221;
- raw and standardized dislocations: 59;
- dislocations with a same-direction 6E impulse: 31;
- dislocations also carrying elevated 6E participation: 23;
- independent development events: 14.

The exact conjunction was substantially rarer than its catalog estimate and
did not show positive expectancy when it occurred.

## Sequential integrity

Seven validation candidates and two confirmation candidates were identified by
timestamp only. Their outcomes were never calculated because development
failed. No downstream state changed.

## Interpretation

V1 rejects the proposition that an extreme, high-participation two-bar 6E
return lead should be followed immediately at the next EUR/USD M15 open. It
does not authorize reversing the direction, weakening thresholds, or promoting
the delayed control. Any materially different lead/lag design must be frozen as
a new hypothesis rather than treated as a V1 repair.
