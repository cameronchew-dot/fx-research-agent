# Universal Tail-Risk Gate V2

## Problem

Several frozen research contracts hard-fail on the worst calendar-month
average without requiring a minimum number of events in that month. A single
stopped trade can therefore define an entire regime-tail estimate. This is too
unstable for low-frequency families, but sparse losing months must not simply
be discarded.

## New policy for future specifications

V2 keeps the positive-month-rate gate across every month with an event. It
changes only the hard tail assessment:

1. A calendar month needs at least three independent events to qualify as a
   hard tail month.
2. At least 12 such months must exist.
3. The worst eligible month must average at least `-0.75R`.
4. The worst rolling six-event window must average at least `-0.75R`, including
   windows that cross month boundaries.

This preserves sparse months in consistency statistics while preventing one
trade from serving as a monthly regime estimate. The rolling sequence gate
still catches concentrated losses regardless of the calendar.

## Compatibility

- Existing frozen contracts and results are not rewritten or reclassified.
- No sealed partition opens automatically.
- New studies must reference `UNIVERSAL_TAIL_RISK_GATE_V2` before outcomes are
  inspected.
- The policy has no paper or live authority.

## First test

`EUR_BOND_SPREAD_CATCHUP_V2` leaves the V1 signal, geometry, costs, and controls
unchanged. V1 development is treated as design/training evidence and cannot
qualify V2. The untouched 2019–2022 partition is the one-shot V2 validation;
2023 onward remains sealed confirmation.
