# Six Mechanism Campaign Bundle

This bundle predeclares six independent EUR/6E research mechanisms. Every
campaign is an immutable `DRAFT`; none has approval, promotion, order, or
execution authority.

| Campaign | Exact input status | Evaluator status |
|---|---|---|
| 6E volume-node migration | Blocked on actual trade-at-price volume profiles | Not implemented; bar volume is explicitly forbidden as a proxy |
| 6E price/open-interest state | Blocked on a causal selected-contract daily open-interest state | Not implemented until the derived state is available |
| IMM-roll spot basis | Blocked on synchronized executable EUR/USD spot basis | Not implemented; futures-only basis proxies are forbidden |
| London-New York flow handoff | Blocked on provider-supplied or bid/ask-classified aggressor flow | Not implemented; candle-sign flow is forbidden |
| EUR/USD idiosyncratic residual | Available from synchronized completed M15 candles and EUR/USD spreads | Implemented for forward-only evaluation after exact hash approval |
| Macro-shock assimilation | Blocked on timestamped consensus surprises and causal front-end rate reactions | Not implemented; calendar actuals alone are forbidden |

The residual evaluator removes an equal-weight ex-EUR dollar factor from
EUR/USD USD-direction returns using a rolling OLS with an intercept. It emits
only the first extreme residual crossing in each non-overlapping outcome
horizon and compares the fade with opposite-direction and delayed-entry
controls.

Registration does not start accrual. Exact payload-hash approval remains a
separate human action, and a completed review remains non-promotional.
