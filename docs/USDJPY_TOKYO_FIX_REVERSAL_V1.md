# USD/JPY Tokyo-Fix Reversal V1

## Question

Does a large, high-participation USD/JPY move into the Japanese bank TTM
determination window reverse after the first completed post-fix M15 boundary?

SMBC states that its TTM is determined from the actual market rate around
09:55 Tokyo time each business day. This study therefore tests a Japanese bank
TTM-window flow effect. It does not claim that Japan has one centralized,
market-wide official fixing benchmark.

## Frozen population

- Japan bank business days exclude weekends, Cabinet Office national holidays,
  December 31, January 2, and January 3.
- Measure USD/JPY displacement and normalized 6J participation from 08:30 to
  10:00 JST. The final M15 bar contains the 09:55 determination window and is
  only available at 10:00.
- Require at least 8 pips and 1.5 times the trailing 20-bank-day median absolute
  displacement, normalized 6J volume at least 1.25 times its trailing median,
  matching spot/futures direction, and no CME roll-session overlap.
- From 10:00–10:45, require a completed opposing M15 body of at least 2 pips
  and at least 20% retracement.
- Development is 2014–2018, validation is 2019–2022, and 2023 onward remains
  sealed unless every earlier gate passes.

## Geometry

- Enter at the next M15 open opposite the inventory-window displacement.
- Stop beyond the inventory-window extreme plus 2 pips, with an 8-pip minimum.
- Target 1.5R, maximum horizon 16 M15 bars, and charge 1.8 pips round trip.
- Compare against opposite-direction and one-hour-delay controls.

The specification was frozen before outcome scoring. It has no strategy,
lifecycle, paper, or live-trading authority.
