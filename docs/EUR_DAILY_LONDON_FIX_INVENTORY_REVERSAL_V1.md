# EUR/USD Daily London-Fix Inventory Reversal V1

This study tests one institutional-flow mechanism: a large EUR/USD move into
the 4 p.m. London fix, accompanied by elevated agreeing CME 6E participation,
partially reverses after the fix as inventory pressure clears.

The specification was frozen before outcomes were read. It requires:

- an eight-pip minimum 14:00–16:00 London displacement, also at least 0.75 times
  the trailing 20-day median absolute displacement;
- pre-fix 6E volume at least 1.25 times its trailing 20-day same-window median;
- agreement between spot and futures pre-fix direction;
- the first completed 16:00–16:30 M5 candle opposing the pre-fix move, with at
  least a one-pip body and ten-percent retracement;
- entry at the next M5 open, stop beyond the pre-fix extreme, 1.5R target,
  two-hour horizon, stop-first ties, and 1.5-pip fixed round-trip cost.

The opposite direction and a 30-minute delayed entry are locked controls.
Development is 2022–2023, validation is 2024–2025, and 2026 is sealed
confirmation. Validation is not opened unless every development gate passes;
confirmation is not opened unless every validation gate passes.

This study is research-only and cannot alter trading or lifecycle state.
