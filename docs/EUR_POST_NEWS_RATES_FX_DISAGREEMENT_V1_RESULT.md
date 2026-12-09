# EUR Post-News Rates/FX Disagreement V1 Result

## Decision

`DEVELOPMENT_REJECTED`

The frozen event-response study was too sparse and did not produce positive
development expectancy. Validation and confirmation remain unopened.

## Population

- 4,399 grouped historical release dates exist in the complete FRED calendar.
- 875 fell inside synchronized EUR/USD, German-bond, and U.S.-bond H1 evidence.
- 285 had the predeclared substantive rates response.
- 264 also had a substantive EUR/USD response.
- 27 showed the exact rates/FX directional disagreement.
- Only 7 were in development; 16 validation candidates were not scored and 4
  confirmation candidates remain sealed.

## Development result

| Route | Events | Average net R | Median net R | Positive rate | Positive-month rate |
| --- | ---: | ---: | ---: | ---: | ---: |
| Rates-implied treatment | 7 | -0.043586R | -1.090047R | 42.86% | 50.00% |
| Opposite direction | 7 | -1.115014R | -1.112951R | 0.00% | 0.00% |
| One-hour delay | 7 | -0.043586R | -1.110236R | 42.86% | 50.00% |

The rates-implied direction beat the opposite-direction control by
`1.071428R` on average, so the sign convention was not arbitrary in this tiny
sample. It did not beat waiting one hour, its average remained negative, its
median was a stopped trade, and it missed every sample and consistency gate.

## Interpretation

This exact V1 cannot advance. The result does not establish that rates contain
no information after macro releases; it shows that requiring a large relative
ten-year bond response, a large opposite EUR/USD response, and immediate
catch-up produced only seven development events and no positive net edge.

No threshold was relaxed after seeing the result. Forecast-surprise data was
never inferred, validation outcomes were never scored, and no strategy,
lifecycle, risk, paper, or live state changed.
