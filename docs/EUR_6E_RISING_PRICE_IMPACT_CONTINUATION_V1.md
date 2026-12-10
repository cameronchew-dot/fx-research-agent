# EUR 6E Rising Price-Impact Continuation V1

## Question

After three consecutive same-direction 6E M15 bars, does increasing price
movement per unit of unusually thin normalized volume identify constrained
liquidity and predict short-horizon EUR/USD continuation?

Market-impact research relates stronger price response to lower depth, and BIS
work notes that thin FX liquidity can amplify a given flow's price impact. The
available Databento package contains completed trades and volume, not market
depth or aggressor side. This study therefore tests one conservative candle-
direction/volume proxy and does not call it OFI, delta, CVD, or observed depth.

Primary references:

- Cont, Kukanov, and Stoikov, "The Price Impact of Order Book Events"
  (Journal of Financial Econometrics, 2014).
- BIS, "Regulation and liquidity provision" (2015).

## Frozen signal

- Three contiguous completed 6E M15 bars must all close in the same direction.
- Every bar must contain at least 10 source minutes and volume between 25% and
  90% of its trailing 20-observation same-local-slot median; summed volume
  ratio must be no more than 2.50.
- The summed open-to-close movement must be at least 6 pips.
- Absolute body pips divided by normalized volume ratio must rise strictly on
  each bar, with the third value at least 1.5 times the first.
- CME roll sessions are excluded. Independent events cannot overlap the full
  primary 16-bar horizon.

## Geometry

- Enter EUR/USD at the next M15 open in the futures sequence direction.
- Stop at the larger of 5 pips or prior completed spot ATR14.
- Target 1.5R, maximum horizon 16 M15 bars, and charge 1.5 pips round trip.
- Controls are reversal at the same entry and continuation delayed one hour.

Development is September 20, 2018 through 2022. Validation is 2023–2024, and
2025 onward remains sealed. The specification was frozen before outcome
scoring and has no lifecycle or execution authority.
