# EUR 6E Falling Price-Impact Reversal V1

## Question

After three consecutive same-direction 6E M15 bars, does sustained volume with
strictly declining price movement per unit of normalized volume identify
exhaustion that predicts a short-horizon EUR/USD reversal?

This is motivated by market-impact research showing that persistent order flow
can have concave impact as liquidity adapts. The available Databento package
does not classify aggressor side, so the study uses completed candle direction
and centralized futures volume only. It does not call that proxy order-flow
imbalance, delta, or CVD.

## Frozen signal

- Three contiguous completed 6E M15 bars must all close in the same direction.
- Every bar must contain at least 10 source minutes and volume at least its
  trailing 20-observation same-local-slot median; summed volume ratio must be
  at least 3.75.
- The summed open-to-close movement must be at least 6 pips.
- Absolute body pips divided by normalized volume ratio must decline strictly
  on each bar, with the third value no more than 60% of the first.
- CME roll sessions are excluded. Independent events cannot overlap the full
  primary 16-bar horizon.

## Geometry

- Enter EUR/USD at the next M15 open opposite the futures sequence.
- Stop at the larger of 5 pips or prior completed spot ATR14.
- Target 1.5R, maximum horizon 16 M15 bars, and charge 1.5 pips round trip.
- Controls are continuation at the same entry and reversal delayed one hour.

Development is September 20, 2018 through 2022. Validation is 2023–2024, and
2025 onward remains sealed. The specification was frozen before outcome
scoring and has no lifecycle or execution authority.

## Result

V1 was rejected in development. Across 668 independent development events,
the reversal treatment averaged `-0.239219R`, had a `-1.110162R` median, and
was positive 39.52% of the time. The continuation control averaged
`-0.179497R`, while waiting one hour before taking the reversal improved the
average to `-0.134818R`. The treatment therefore failed absolute expectancy,
median, consistency, tail, and both paired-control gates.

The 325 validation candidates were not scored, and the 290 confirmation
candidates remain sealed. This rejection applies to the exact frozen proxy;
it does not establish that true aggressor-side order flow or CVD lacks value.
See `docs/EUR_6E_FALLING_PRICE_IMPACT_REVERSAL_V1_RESULT.md`.
