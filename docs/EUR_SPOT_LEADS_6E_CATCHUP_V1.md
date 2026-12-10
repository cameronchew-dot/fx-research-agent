# EUR Spot Leads 6E Catch-up V1

## Question

When EUR/USD spot makes a standardized two-bar move that materially outruns
Euro FX futures while 6E participation is thin, do 6E futures subsequently
catch up in the spot direction?

This is the causal reverse of the rejected futures-leads-spot dislocation
study. Literature more commonly reports futures leading cash price discovery,
so the spot-leading direction is treated as a speculative hypothesis rather
than an assumed market fact.

Primary references:

- Federal Reserve IFDP 871, "Real-Time Price Discovery in Global Stock, Bond
  and Foreign Exchange Markets" (2006).
- BIS Working Paper 1094, "The foreign exchange market" (2023).

## Frozen signal

- Use synchronized completed EUR/USD and causally stitched 6E M15 bars.
- Compare two-bar log returns and define the residual as spot return minus 6E
  return.
- Standardize residuals against the prior 40 observations from the same New
  York local quarter-hour using median and median absolute deviation.
- Require absolute residual at least `0.03%`, absolute robust z-score at least
  `2.5`, and absolute spot return at least `0.02%`.
- Require the spot return to agree with the residual direction and current 6E
  volume between `0.25x` and `0.90x` its causal same-slot median.
- Exclude windows touching a declared CME roll session.
- Positive residual implies long 6E; negative residual implies short 6E.
- Keep the first event, then skip the eight-bar primary horizon.

## Frozen research geometry

- Enter the normalized causal 6E series at the next M15 open.
- Stop at the larger of six pips or prior completed 6E ATR14; target `1.5R`.
- Exit after eight M15 bars if neither stop nor target is reached.
- Charge one pip round trip and resolve same-bar ties stop-first.
- Compare with the opposite direction and a one-M15 delayed entry.

Development is September 20, 2018 through 2022. Validation is 2023–2024, and
2025 onward remains sealed. This is a futures research result, not an OANDA
spot strategy, and it has no lifecycle or execution authority.

## Result

V1 was rejected in development. Only eight independent events qualified, all
in three development months. The 6E continuation treatment averaged
`-0.281073R`, had a `-1.039549R` median, and was positive 37.50% of the time.
The same-entry opposite control averaged `-0.198637R`, while delaying the
catch-up entry one M15 bar improved the average to `-0.040023R`.

No validation or confirmation candidates existed. The mechanism therefore
failed frequency, absolute expectancy, consistency, and both paired-control
comparisons. See `docs/EUR_SPOT_LEADS_6E_CATCHUP_V1_RESULT.md`.
