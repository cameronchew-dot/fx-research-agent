# Roadmap

## Operations

- Low-noise Discord notifications cover sample-gate crossings, ingest failures,
  and machine proposals awaiting review. They stay inert until the dedicated
  webhook variable is configured locally.

## Phase 1: system of record

- Import the seven EUR agent hypotheses as immutable genesis history.
- Produce one consolidated backlog and status report.
- Validate sanitized market-data manifests and reject sensitive fields.
- Preserve source repository, commit, path, timestamps, and payload hashes.
- Import compressed forward market-data deltas and report freshness, gaps, and
  row counts without broker credentials.
- Import sanitized forward episode, objective-level, context, and baseline
  outcome evidence while keeping outcome sources separate.

## Phase 2: controlled research campaigns

- Register immutable draft campaign records for one pair and one mechanism at a time.
- Require an exact payload-hash match and named human approval before sealing
  an experiment specification; approval never starts a run automatically.
- Lock exact hypotheses, geometry, controls, holdouts, and stopping rules before testing.
- Import completed-candle and market-proxy exports from the credentialed collector.
- Track every run, failure, control, and finding without overwriting history.
- Register the outcome-blind `EUR_USD_MOTIF_CONFIRMATION_V1` selection before
  implementing its development-only evaluator; keep 2023+ data sealed.
- Maintain the three exact-hash-approved EUR/USD campaigns as one fixed
  confirmatory batch: trend/location/room, spread/liquidity degradation, and
  first-touch versus repeat-touch degradation.
- Maintain a separate seven-slot literature-replication batch. Campaign 4 is a
  fixed G10 MOM(1,1) cross-sectional excess-return replication; Campaigns 5-10
  are reserved for carry, value, economic momentum, output-gap differential,
  central-bank restrictiveness, and USD/JPY intervention regime research.
- Require every multi-instrument campaign to have complete per-instrument data
  classes before evaluation. Data-blocked campaigns are skipped without
  interrupting ready forward campaigns.
- Follow `G10_MOMENTUM_DATA_SOURCE_PLAN.md` for Campaign 4. Do not reinterpret
  public spot histories as the missing historical financing/forward leg.
- Campaign 6 is the single locked five-year real-exchange-rate value
  replication in `G10_VALUE_CAMPAIGN.md`. It uses BIS spot and official OECD
  CPI with a fixed two-month information lag and never claims to measure
  financing-inclusive currency excess returns. Its locked run failed the
  chronological OOS gate; see `CAMPAIGN_6_RESULT.md`. It is closed and does not
  consume an active literature-batch slot.
- Campaign 9 is one locked inflation-adjusted central-bank stance-shift test,
  documented in `G10_POLICY_STANCE_CAMPAIGN.md`. Its specification and code
  were committed before historical inspection. The exact strategy was negative
  in development, OOS, and dated confirmation and is closed; see
  `CAMPAIGN_9_RESULT.md`. The positive opposite-direction control is post-result
  evidence only and cannot be recycled against the used holdout.
- Campaign 7 is one locked 60-month industrial-production momentum test on the
  six-currency subset with complete OECD monthly history. Its exact universe,
  two-month information lag, top-two/bottom-two construction, costs, and
  controls are documented in `G10_ECONOMIC_MOMENTUM_CAMPAIGN.md`. Its locked
  run failed chronological OOS and the stale-signal control; see
  `CAMPAIGN_7_RESULT.md`. It is closed and does not consume an active
  literature-batch slot.
- Campaign 8 is one locked recursive Hamilton output-gap test using the same
  official industrial-production source but a distinct cyclical-residual
  mechanism. Its filter, lag, portfolio, costs, controls, and real-time-vintage
  caveat are documented in `G10_OUTPUT_GAP_CAMPAIGN.md`. Its locked run failed
  chronological OOS, cost stress, and the stale-signal control; see
  `CAMPAIGN_8_RESULT.md`. It is closed and does not consume an active
  literature-batch slot.
- Campaign 10 is a locked retrospective audit of official Japanese USD/JPY
  intervention episodes. Exact MOF dates are delayed labels, so the audit can
  only support later observable-proxy design and can never directly become a
  strategy or lifecycle profile. Policy-aligned returns were positive in
  development, chronological OOS, dated confirmation, and cost stress, but the
  audit failed its predeclared +60-trading-day control and minimum dated-control
  sample gate. It is closed without a proxy campaign; see
  `CAMPAIGN_10_RESULT.md`.
- Evaluate only approved campaigns with governed batch membership, using
  post-approval evidence deduplicated by independent episode and separated by
  outcome source. Approved unbatched campaigns remain inactive and visible.
- Persist immutable run and finding records; sample completion permits human
  review, never automatic promotion or downstream activation.

## Phase 3: token-efficient assistance

- Use deterministic screening to find data gaps, near-misses, and unanswered questions.
- Run approved deterministic evaluations daily and immediately when a sealed
  sample threshold is first crossed.
- Preserve the original three-campaign batch and permit a separate seven-slot
  batch, for ten governed campaign slots total. Apply each batch's locked
  Holm-Bonferroni familywise-error policy independently.
- Permit one bounded weekly Anthropic proposal cycle to draft no more than
  three proposals, only into `PROPOSED` state.
- Keep proposal context blind to findings, net R, and hidden holdouts; reject
  duplicate and unavailable-data proposals deterministically.
- Require human approval before predeclaration or experiment execution.
- Record model, prompt, input hashes, token use, and proposal lineage.

## Phase 4: downstream handoff

- Build signed/checksummed, market-only research packs.
- Require explicit human approval for export.
- Let each receiving bot or agent apply its own validation and lifecycle gates.
- Never grant this repository shadow, paper, promo, live, or order authority.

## Phase 5: raw FX motif discovery

- Seal historical EUR/USD M15/H1/H4/D candles through the existing one-way,
  market-only export boundary.
- Build a versioned point-in-time feature matrix with no strategy labels or
  future outcomes.
- Fit deterministic development-only clusters and assign stable machine IDs.
- Record the full cluster x direction x horizon hypothesis budget before any
  outcome evaluation and require Holm-Bonferroni correction later.
- Keep validation and the 2025+ holdout untouched until a human chooses and
  predeclares an exact cluster expression.
- Add runtime matching, forward snapshots, decay retirement, and dormant
  reactivation only after a motif survives the full confirmation pipeline.
- Archive the completed V1 motif evaluation as `NO_DEVELOPMENT_SURVIVORS`; do
  not retune these five states or open validation in response to rejection.

## Phase 6: cross-market FX context discovery

- Audit sealed historical coverage before building a feature matrix.
- Use EUR/GBP and EUR/JPY for EUR-specific confirmation, gold for broad-dollar
  context, SPX500/NAS100 for risk regime, and US/German ten-year bond CFDs for
  yield-shock proxies.
- Require completed-bar, point-in-time joins at every EUR/USD M15 decision.
- Keep Markov/HMM snapshots, partial GARCH history, and incomplete release-
  lagged macro histories outside V1.
- Freeze the exact development feature set and cluster budget before reading
  any outcome; keep 2023-2024 validation and 2025+ holdout sealed.
- Permit no campaign, downstream export, paper, or live authority from coverage
  readiness alone.
- Coverage, the 106,426-row matrix, and the frozen 20-cluster descriptive run
  are complete. No direction, geometry, or outcome comparison has been assigned.
- Next require a small blind human selection and a separate immutable
  predeclaration before implementing any development outcome evaluator.
- The blind selection and separate predeclaration were completed in the EUR/USD
  research repository. All three selected cross-mechanism interactions failed
  development; validation and holdout remained sealed. Their normalized,
  checksummed rejection records are imported through the external-result
  boundary and have no downstream authority.

## Phase 7: immutable external result reconciliation

- Accept only checksummed `FX_RESEARCH_RESULT_MANIFEST_V1` packages from the
  locked bot-research export boundary.
- Reject account, credential, balance, order, position, token, and transaction
  fields, as well as any package claiming promotion or execution authority.
- Store package manifests and result records immutably; conflicting rewrites of
  an existing result ID fail closed.
- Keep external results visible in the system-of-record status without
  reclassifying them as approved forward campaigns.
- Reconcile immediately when a completed result package appears and once daily
  as a fallback. Notify only on rejected or conflicting packages; unchanged
  packages remain silent.

## Phase 8: multi-pair market boundary and pair-native discovery

- Collect AUD/USD, USD/JPY, and GBP/USD market-only candles, spreads, and
  bid/ask snapshots through the separate read-only exporter.
- Keep each pair's discovery identity, pip size, costs, validation, and
  lifecycle independent. Never inherit EUR/USD approvals.
- Maintain the portfolio opportunity report as a cadence/overlap diagnostic;
  raw candidate frequency is not validated edge.
- Archive pair-native motif batch V1 as `NO_DEVELOPMENT_SURVIVORS` across all
  27 frozen hypotheses. Do not retune it or open validation/holdout.
- Keep the CME 6E/6J/6A context contract inert until a centralized feed with
  product, roll, timestamp, and aggressor-side provenance is configured.
- Prefer new economically motivated, predeclared mechanisms over another broad
  price-pattern sweep.
- Reconcile every frozen pair-research decision through the immutable external
  result boundary and publish one pair/mechanism inventory. Historical terminal
  results from AUD/USD, USD/JPY, GBP/USD, USD/CAD, and EUR/CHF are represented;
  missing pairs remain explicitly `UNTESTED` rather than being treated as
  rejected or silently rerun.

## Phase 9: official positioning mechanism

- Freeze one three-pair CFTC TFF leveraged-money crowding-reversal test before
  inspecting outcomes.
- Use prior-only positioning statistics and an eight-day report-availability
  lag so Tuesday positions never leak into an earlier decision.
- Treat each newly re-armed extreme episode as one independent event and forbid
  overlapping primary holding windows.
- Require opposite-direction and 26-week shifted-event controls plus
  Holm-Bonferroni correction across EUR/USD, USD/JPY, and AUD/USD.
- Keep 2017-2021 validation and the 2022+ holdout sealed during development.
- Permit no downstream export, paper, live, account, or order authority.
- Archive V1 as `NO_DEVELOPMENT_SURVIVORS`. USD/JPY's positive small-sample
  result remains a descriptive lead only; do not retune V1 or open its sealed
  partitions. See `CFTC_TFF_FX_CROWDING_RESULT.md`.

## Phase 9A: centralized futures context selection

- Preserve the causal 6E/6J/6A continuous series, roll schedules, point-in-time
  definitions, official statistics, and declared degraded-session exclusions.
- Freeze one shared prior-day accepted-breakout/retest setup before reading
  outcomes; use next-M15-open entry, fixed pair costs, stop-first ties, and
  non-overlapping independent horizons.
- Test exactly three context filters: aligned high-volume confirmation,
  rising-open-interest plus aligned-settlement confirmation, and full
  confluence. Correct the three-test family with Holm-Bonferroni.
- Keep pair breakdowns descriptive and use the pooled three-pair panel as the
  only confirmatory population.
- Archive the completed development run as `NO_DEVELOPMENT_SURVIVORS`. Do not
  retune thresholds or geometry, and do not open 2023-2024 validation or the
  2025+ dated confirmation split. See
  `CME_FUTURES_CONTEXT_BREAKOUT_RETEST_RESULT.md`.

## Phase 9B: futures-native participation shocks

- Freeze two mutually exclusive centralized-futures mechanisms: acceptance
  continuation and failed-auction reversal after simultaneous volume and range
  shocks.
- Define both shock baselines from the same local quarter-hour over the prior
  20 available observations only. Require volume ratio `>=1.75`, true-range
  ratio `>=1.5`, and completed futures/spot M15 alignment.
- Use next-spot-M15-open execution, ATR risk, fixed pair costs, opposite-side
  and one-hour-delayed paired controls, non-overlapping horizons, and Holm
  correction across the two mechanisms.
- Archive V1 as `NO_DEVELOPMENT_SURVIVORS`: continuation and reversal were
  both materially negative and underperformed their controls. Do not retune or
  open the sealed 2023+ partitions. See
  `CME_FUTURES_PARTICIPATION_SHOCK_RESULT.md`.

## Phase 10: cross-system edge forensics and focused forward learning

- Keep the retrospective CME live-data cost ablation explicit: the spot-only,
  trades/volume, official-statistics, and full-confluence populations were all
  negative in locked development. Do not purchase a recurring live CME feed
  without a new preregistered mechanism that demonstrates positive absolute
  expectancy and incremental value. See `CME_LIVE_DATA_COST_ABLATION_V1.md`.

- Maintain one read-only report across immutable non-EUR research results,
  exact EUR/USD lifecycle profiles, and deduplicated EUR-agent forward
  episodes. Never pool these evidence classes.
- Pause broad pair-pattern expansion after only 1 of 20 R-based non-EUR studies
  produced positive development expectancy, with widespread control, OOS, and
  cost failures.
- Keep the three exact historically positive EUR/USD lifecycle profiles
  unchanged while they await exact forward matches.
- Accumulate strictly deduplicated forward evidence for HTF-aligned trend
  pullback continuation and VWAP reclaim / mean reversion. Their initial
  +0.250R averages each have only four episodes and remain descriptive until
  the locked sample threshold is reached.
- Prioritize prospective direction and whipsaw discrimination over additional
  raw emitters. Treat spread add-back figures as diagnostics, never proof of
  zero-cost edge.
- Require a new economic mechanism and immutable predeclaration before opening
  another pair campaign. See
  `CROSS_SYSTEM_EDGE_FORENSICS_RESULT_2026-11-01.md`.

## Phase 11: Alpaca short-horizon diagnostics

- Archive SPY morning-to-last-half-hour momentum as a decisive cost-adjusted
  failure. Do not change its exit, add a threshold, or condition on volume
  after reading the result.
- Archive the cross-asset five-session overshoot reversal as a positive but
  unproven near-miss that failed significance, paired controls, and the locked
  positive-rate gate. Do not rescue it with a geometry sweep.
- Archive QQQ negative overnight-gap first-half-hour reversal as a decisive
  validation and dated-confirmation failure. It produced about 2.27 trades per
  week but negative gross and net expectancy in both untouched partitions.
- Archive sector ETF cross-sectional overnight-dislocation reversal as a
  decisive failure. It achieved the desired candidate cadence at 4.46 events
  per week in validation plus dated confirmation, but gross expectancy was
  negative, net expectancy was `-0.0415%` per event at 2 basis points per side,
  Sharpe was `-1.08`, and maximum drawdown was `-39.71%`.
- Treat candidate frequency and validated tradability as separate objectives.
  Do not activate a frequent emitter merely to reach a weekly trade quota.
- Close the current two-member overnight-reversal family without universe,
  gap, dispersion, entry, exit, or holding-window rescue sweeps.
- Do not send a historically negative base population to an LLM selector.
  Context memory and calibrated probabilities may be tested only on a new,
  separately predeclared forward population with strict past-only retrieval,
  immutable arms, and no automatic policy changes.
- Keep the monthly delayed cross-asset allocation operationally separate from
  all failed short-horizon diagnostics.

