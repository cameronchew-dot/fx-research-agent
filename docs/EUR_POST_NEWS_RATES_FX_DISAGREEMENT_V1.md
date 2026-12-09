# EUR Post-News Rates/FX Disagreement V1

## Question

After a scheduled high-impact U.S. 08:30 New York data release, does EUR/USD
catch up to the direction implied by the German-versus-U.S. ten-year bond-price
response when its initial event-hour move points the other way?

## Frozen population

- Release dates come from the official FRED release-date endpoint for retail
  sales, CPI, PPI, Employment Situation, GDP, and Personal Income and Outlays.
- Their established 08:30 New York release time is assigned with DST-aware
  conversion. Simultaneous releases form one event.
- Forecast and realized surprise values are deliberately not used. This is a
  response-disagreement study, not a consensus-surprise study.
- Development is 2014–2018, validation is 2019–2022, and 2023 onward remains
  sealed unless every earlier gate passes.

## Signal and geometry

- Compute the event-hour German bond-price return minus the U.S. bond-price
  return. Positive values imply lower relative German yields and therefore a
  short EUR/USD direction; negative values imply long EUR/USD.
- Require an absolute differential move of 0.03%, a causal robust z-score of
  at least 1.5 against the previous 40 matching local-hour observations, and a
  EUR/USD event-hour move of at least 3 pips in the opposite direction.
- Enter at the next H1 open in the rates-implied direction.
- Stop at the larger of 12 pips or one H1 ATR14, target 1.5R, and close after
  six H1 bars if neither boundary is reached. Charge 1.9 pips round trip.
- Compare with opposite-direction and one-hour-delay controls.

The contract was frozen before outcome scoring. The study has no strategy,
lifecycle, paper, or live-trading authority.
