# EUR Bond-Spread Catch-Up V1

## Data constraint and question

The preferred short-rate hypothesis requires matched intraday US and German
two-year instruments. OANDA provides US two-year candles but no matching
German two-year instrument, so that hypothesis remains blocked rather than
being tested with mismatched maturities.

V1 instead tests the separate cataloged mechanism: does a large relative move
in German versus US ten-year bond-price proxies lead a subsequent EUR/USD move
when FX has not yet materially reacted?

## Frozen signal

- Use completed H1 EUR/USD, `DE10YB_EUR`, and `USB10Y_USD` candles only.
- Measure three-hour log returns and define the spread shock as German bond
  return minus US Treasury bond return.
- Standardize the spread against the prior 40 observations from the same New
  York local hour using median and median absolute deviation.
- Require absolute robust z-score at least `2.0` and absolute raw spread at
  least `0.05%`.
- Require EUR/USD's same-window absolute move to be no more than `0.25` of its
  completed H1 ATR14, preserving a genuine catch-up condition.
- German bond-price outperformance implies short EUR/USD; US bond-price
  outperformance implies long EUR/USD.
- Keep the first event, then skip the six-hour primary horizon.

## Frozen expression and controls

- Enter at the next H1 open.
- Stop at the larger of 12 pips or one ATR14; target `1.5R`.
- Exit after six H1 bars if neither stop nor target is reached.
- Charge 1.9 pips round trip and resolve same-bar ties stop-first.
- Compare with the opposite direction at the same event and a one-H1 delayed
  entry in the treatment direction.

## Sequential evidence

- Development: 2014–2018.
- Validation: 2019–2022, opened only after every development gate passes.
- Confirmation: 2023 onward, sealed unless every validation gate passes.

The exact contract is `config/eur_bond_spread_catchup_v1.json`. The study is
research only and cannot alter lifecycle or execution state.
