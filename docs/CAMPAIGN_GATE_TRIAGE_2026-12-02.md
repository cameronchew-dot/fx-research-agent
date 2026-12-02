# Governed Campaign Gate Triage - 2026-12-02

This review uses immutable forward evidence evaluated through 2026-12-02.
Headline campaign counts are not treated as sufficient by themselves. Treatment,
comparator, and confirmatory cohorts are reviewed separately under each locked
campaign specification.

| Campaign | Relevant priced evidence | Locked result | Decision |
| --- | ---: | --- | --- |
| Asia-range compression London breakout | Treatment 0 / 40 | No post-approval treatment sample | Continue accrual |
| HTF trend pullback | Confirmation 7 / 30, average `-0.987627R` | Confirmatory epoch remains below its gate | Continue accrual |
| Repeat-touch degradation | Treatment 52, comparator 176; treatment `-0.315679R`, lift `-0.151991R` | Fully sampled and fails positive treatment and lift gates | Rejected and parked |
| London ORB reversal V3 | Treatment 17 / 30, comparator 17 / 30; lift `-0.273542R` | Paired first-review gate not reached | Continue accrual |
| Accepted objective breakout/retest | Treatment 103; average `-0.129174R` | Fully sampled and fails positive expectancy gate | Rejected and parked |
| Prior-week/month failed auction | Treatment 17 / 30; average `-0.247452R` | First-review gate not reached | Continue accrual |
| Session VWAP reclaim | Confirmation 10 / 30; average `+0.134000R` | Positive but confirmatory epoch remains below its gate | Continue accrual |
| Session VWAP stretch reversion | Treatment 47; average `-0.058224R` | Fully sampled and fails positive expectancy gate | Rejected and parked |
| Spread/liquidity degradation | Treatment 0 / 30, comparator 226 | High-spread treatment condition has not occurred | Continue accrual |
| Trend/location/room | Treatment 24 / 30, comparator 203; treatment `-0.170768R`, lift `+0.026896R` | Treatment gate is six episodes short and expectancy is currently negative | Continue accrual |

## Evaluation correction

Evaluation logic V3 separates sample sufficiency from performance success.
Reaching the locked treatment and comparator counts now produces a human-review
state whether the performance gates pass or fail. `sample_gates_met` records
sample sufficiency, while `success_gates_met` and `gate_outcome` report the
directional result. This prevents fully sampled negative campaigns from
remaining in `ACCRUING_NO_CONCLUSION` indefinitely.

Parking preserves every immutable campaign, experiment, run, finding, and
review record. It grants no downstream or execution authority and frees the
governed slot for a distinct future campaign.

The three reject reviews and parking events were recorded after reevaluation
under logic V3. The governed active count consequently moved from ten to seven,
leaving three real slots available.
