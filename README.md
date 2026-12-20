# FX Research Agent

An isolated, token-efficient research workspace for proposing, predeclaring,
testing, and reviewing FX hypotheses. It is not a trading service.

The December 10 forward mechanism bundle adds four inert campaigns: EUR/USD
spread-shock normalization reversal, failed auction after a quote-liquidity
vacuum, synthetic EUR-cross breadth catch-up, and ex-EUR dollar-major breadth
catch-up. Their exact frozen specifications and controls are documented in
`docs/FOUR_FORWARD_MECHANISM_CAMPAIGNS_2026-12-10.md`.

## Authority boundary

The research agent has no OANDA credentials and no broker code. Market data is
collected by a separate credentialed collector and exported through a sanitized,
immutable manifest. Exports may contain candles, bid/ask snapshots, spreads,
tick-rate and quote-pressure proxies, regime features, and data-quality flags.
They may not contain account, position, balance, order, transaction, token, or
credential fields.

Spot FX has no centralized tape. Any CVD-like field is explicitly labeled as an
OANDA venue quote/tick-pressure proxy, never as true market-wide volume.

## System of record

The supervisor discovers `eur_bot` and `eur_agent` as sibling repositories of
this checkout. Set `FX_RESEARCH_RUNTIME_ROOT` when all three repositories share
a different parent directory, or use `FX_RESEARCH_EUR_BOT_ROOT` and
`FX_RESEARCH_EUR_AGENT_ROOT` for individual overrides. This keeps one portable
configuration for macOS development and Linux runtime deployment.

This repository becomes the canonical home for new research hypotheses. The
seven EUR agent records are imported once as immutable genesis history. The EUR
agent retains its existing rows as a historical downstream mirror.

On the VPS, `ops/research_storage_backup.py` creates an integrity-checked SQLite
backup and retains the latest three copies by default. It is designed to run
from the shared Friday-close runtime backup service.

Versioned systemd units under `ops/systemd/` replace the Mac launch agents on
the production runtime. They schedule bot and agent exports, immutable research
ingestion, daily campaign evaluation, and weekly governed proposals. None of
these units has broker credentials or order authority.

The weekly Databento price check runs after Friday close and reports any 6E,
6J, or 6A refresh gap plus its estimated cost. It cannot submit jobs or spend
credit. Submission remains an explicit operator action with a reviewed dollar
cap. A completed manual ingest rebuilds the continuous/OI datasets, reconciles
approved campaigns, and sends a low-noise notification only for a new
independent episode or a crossed sample gate.

All supervisor commands sharing the research database are serialized through
an advisory lock. `FX_RESEARCH_DB_LOCK_TIMEOUT_SECONDS` controls how long a
job waits for another supervisor job (default: 1800 seconds), while
`FX_RESEARCH_SQLITE_BUSY_TIMEOUT_SECONDS` controls SQLite's own bounded wait
(default: 300 seconds). File databases use WAL mode; immutable campaign and
evidence records are unchanged.

Evidence syncs only trigger threshold evaluation when they register a new
manifest, and the refresh is routed by instrument plus required data class.
Empty syncs report `SKIPPED_NO_NEW_EVIDENCE`. The daily evaluation remains a
full reconciliation. The latest command runtime and database-lock wait are
written to `data/supervisor_runtime_status.json`.

The shared `eur-runtime-backup` service runs after Friday's market close and
backs up all three SQLite systems. The FX research backup keeps exactly the
latest three verified copies.

```bash
python3 ops/research_supervisor.py init-db
python3 ops/research_supervisor.py import-genesis
python3 ops/research_supervisor.py status
python3 ops/research_supervisor.py backlog
python3 ops/research_supervisor.py sync-market-exports
python3 ops/research_supervisor.py market-data-status
python3 ops/research_supervisor.py portfolio-opportunity-report
python3 ops/research_supervisor.py futures-context-status
python3 ops/research_supervisor.py literature-panel-status
python3 ops/research_supervisor.py sync-research-evidence
python3 ops/research_supervisor.py research-evidence-status
python3 ops/research_supervisor.py register-campaign
python3 ops/research_supervisor.py park-campaign CAMPAIGN_ID --expected-payload-hash HASH --parked-by NAME --reason "Reason"
python3 ops/research_supervisor.py campaign-readiness CAMPAIGN_EUR_TREND_LOCATION_RANGE_FORWARD_V1
python3 ops/research_supervisor.py campaign-status
python3 ops/research_supervisor.py run-campaign CAMPAIGN_EUR_TREND_LOCATION_RANGE_FORWARD_V1
python3 ops/research_supervisor.py experiment-status CAMPAIGN_EUR_TREND_LOCATION_RANGE_FORWARD_V1
python3 ops/research_supervisor.py register-autonomy-policy
python3 ops/research_supervisor.py register-batch
python3 ops/research_supervisor.py automation-status
python3 ops/research_supervisor.py batch-status
python3 ops/research_supervisor.py add-campaign-to-batch BATCH_ID CAMPAIGN_ID --added-by CAMERON --reason "Reviewed"
python3 ops/research_supervisor.py refresh-approved-campaigns --trigger MANUAL
python3 ops/research_supervisor.py proposal-cycle
python3 ops/research_supervisor.py proposal-status
python3 ops/research_supervisor.py review-hypothesis HYPOTHESIS_ID --decision REJECT --reviewed-by CAMERON --reason "Reviewed"
python3 ops/research_supervisor.py motif-build-matrix
python3 ops/research_supervisor.py motif-discover --matrix-metadata data/motif_discovery/MATRIX_ID.json
python3 ops/research_supervisor.py motif-predeclare
python3 ops/research_supervisor.py motif-register-evaluation
python3 ops/research_supervisor.py motif-evaluate-development --matrix-metadata data/motif_discovery/MATRIX_ID.json
python3 ops/research_supervisor.py motif-status
python3 ops/research_supervisor.py context-coverage-audit
python3 ops/research_supervisor.py context-build-matrix
python3 ops/research_supervisor.py context-discover --matrix-metadata data/context_discovery/MATRIX_ID.json
python3 ops/research_supervisor.py context-discovery-status
python3 ops/research_supervisor.py context-export-labels --matrix-metadata data/context_discovery/MATRIX_ID.json
python3 ops/research_supervisor.py signal-regime-enrichment
python3 ops/research_supervisor.py signal-context-forensics
python3 ops/research_supervisor.py exit-management-research
python3 ops/research_supervisor.py family-context-v2-coverage
python3 ops/research_supervisor.py family-markov-cme-v2
python3 ops/research_supervisor.py family-garch-cme-htf
python3 ops/research_supervisor.py london-fix-inventory-reversal
python3 ops/research_supervisor.py cme-absorption-reversal
python3 ops/research_supervisor.py bond-spread-catchup
python3 ops/research_supervisor.py bond-spread-catchup-v2
python3 ops/research_supervisor.py spot-6e-dislocation-repair
python3 ops/research_supervisor.py ecb-fix-inventory-reversal
python3 ops/fred_us_release_calendar_extract.py
python3 ops/research_supervisor.py post-news-rates-fx-disagreement
python3 ops/japan_bank_holiday_extract.py
python3 ops/research_supervisor.py tokyo-fix-reversal
python3 ops/research_supervisor.py falling-price-impact-reversal
python3 ops/research_supervisor.py rising-price-impact-continuation
python3 ops/research_supervisor.py spot-leads-6e-catchup
python3 ops/databento_refresh_monitor.py --notify
python3 ops/databento_incremental_refresh.py ingest DOWNLOAD_DIR --product 6E
```

## Universal family context V2

The V2 lane asks whether richer causal context improves discrimination across
the corrected EUR/USD family universe. Its coverage audit is outcome-blind and
keeps HMM, quote pressure, Markov, GARCH, and CME eligibility separate rather
than pooling partially available sources. The current primary experiment uses
only completed M15 Markov state and completed 6E futures bars. Its exact
features, chronological split, and development gates are frozen in
`config/universal_family_markov_cme_v2.json`; confirmation remains sealed unless
every development gate passes. Neither command has lifecycle or execution
authority.

The frozen primary experiment failed development: AUC improved only `0.004278`,
Brier score worsened `0.002982`, and top-quintile average net R worsened
`0.011783R`. Its 6,251-event confirmation set remains sealed. See
`docs/UNIVERSAL_FAMILY_MARKOV_CME_V2_RESULT.md`.

The separately frozen HTF cohort compares family identity against causal
walk-forward GARCH state plus completed trailing-window 6E context for H4 and
daily events. Its specification is
`config/universal_family_garch_cme_htf_v1_1.json`. It is an independent
development test and does not reopen the rejected M15 confirmation set.

The corrected V1.1 HTF study also failed development: AUC fell `0.068578`,
Brier score worsened `0.015822`, and top-quintile average net R fell
`0.159026R`. Its 395-event confirmation set remains sealed. See
`docs/UNIVERSAL_FAMILY_GARCH_CME_HTF_V1_RESULT.md`.

The first post-universal mechanism study is the daily London-fix inventory
reversal. It combines a large pre-fix spot displacement, elevated agreeing 6E
participation, and a completed post-fix reversal candle. The 2026 confirmation
period remains sealed. See `docs/EUR_DAILY_LONDON_FIX_INVENTORY_REVERSAL_V1.md`.

V1 was a meaningful but insufficient near-miss: `+0.085445R` average,
`55.36%` positive trades, and strong separation from the opposite direction,
but fewer than 60 development events, no edge over the delayed-entry control,
and unacceptable worst-month behavior. Validation and confirmation remain
sealed. See `docs/EUR_DAILY_LONDON_FIX_INVENTORY_REVERSAL_V1_RESULT.md`.

The next frozen mechanism study asks whether centralized 6E participation can
identify absorption at EUR/USD prior-day extremes. It requires elevated
same-slot futures volume, unusually low futures true range, and a completed
failed spot level test. Development, validation, and sealed confirmation are
chronologically separated. See
`docs/EUR_6E_ABSORPTION_PRIOR_DAY_REVERSAL_V1.md`.

V1 was rejected in development. Only 2 development events met the exact
definition; both earned `+1.2R` net, but the one-bar delayed control earned the
same result. The 60-event minimum and delay-control edge gate therefore failed.
Validation was not scored and confirmation remained sealed. See
`docs/EUR_6E_ABSORPTION_PRIOR_DAY_REVERSAL_V1_RESULT.md`.

The next frozen lead/lag study uses matched H1 German and US ten-year bond
proxies. It requires a robust differential shock while EUR/USD remains within
one-quarter ATR of its pre-shock level, then tests next-hour FX catch-up against
opposite-direction and delayed-entry controls. The preferred matched two-year
version remains blocked by the absence of German two-year intraday history.
See `docs/EUR_BOND_SPREAD_CATCHUP_V1.md`.

V1 was a strong development near-miss: 156 independent events averaged
`+0.121546R`, the median was `+0.135434R`, 51.92% were positive, and the signal
beat both controls. Eight of nine gates passed. The sole failure was the
worst-month gate: September 2014 contained one event, a stopped trade at
`-1.158333R`. Under the frozen contract that still rejects V1, so validation
and confirmation remain sealed. See
`docs/EUR_BOND_SPREAD_CATCHUP_V1_RESULT.md`.

Future research specifications use the universal V2 tail gate rather than
allowing one-event months to hard-fail a regime-tail test. Sparse months remain
in all-month consistency; hard tail checks require at least three events and a
separate rolling six-event loss-cluster test. Existing studies are not
reclassified. See `docs/UNIVERSAL_TAIL_RISK_GATE_V2.md`.

The first V2 test rejected the bond-spread catch-up mechanism in untouched
2019–2022 validation. Across 225 events it averaged `-0.282782R`, had a
`-1.067892R` median, and was positive only 32.44% of the time. The opposite
direction averaged `+0.089457R`, so this was broad validation decay rather than
an artifact of the old sparse-month gate. The 2023+ confirmation set remains
sealed. See `docs/EUR_BOND_SPREAD_CATCHUP_V2_RESULT.md`.

The next frozen mechanism tests spot–6E dislocation repair. It admits only
high-participation futures impulses that materially outrun spot, excludes roll
sessions, and evaluates next-M15 EUR/USD catch-up under the universal V2 tail
policy. See `docs/EUR_SPOT_6E_DISLOCATION_REPAIR_V1.md`.

V1 was rejected in development. Only 14 independent events qualified; they
averaged `-0.307680R`, had a `-0.985117R` median, and were positive 35.71% of
the time. Waiting one M15 bar improved the average to nearly flat, directly
contradicting the immediate catch-up claim. Validation and confirmation remain
sealed. See `docs/EUR_SPOT_6E_DISLOCATION_REPAIR_V1_RESULT.md`.

The next institutional-flow study is the ECB reference-rate determination
window. It combines a large 12:30–14:10 Brussels-time displacement, elevated
agreeing 6E participation, and a completed post-window reversal candle. The
official determination window is distinct from the later publication time.
See `docs/EUR_ECB_FIX_INVENTORY_REVERSAL_V1.md`.

V1 was rejected in development. Its 33 events averaged `-0.286316R`, had a
`-1.084821R` median, and were positive only 36.36% of the time. Both the
opposite-direction and 30-minute-delay controls performed better. Validation
and confirmation remain sealed. See
`docs/EUR_ECB_FIX_INVENTORY_REVERSAL_V1_RESULT.md`.

The next frozen macro study tests whether EUR/USD catches up to the direction
implied by the relative German/U.S. ten-year bond-price response after six
official U.S. 08:30 New York release families when spot initially moves the
other way. Release dates are extracted into a hashed immutable calendar;
forecast-surprise values are not inferred. See
`docs/EUR_POST_NEWS_RATES_FX_DISAGREEMENT_V1.md`.

V1 was rejected in development. Only 7 events qualified; they averaged
`-0.043586R`, had a `-1.090047R` median, and were positive 42.86% of the time.
The rates-implied route strongly beat the opposite-direction control but did
not beat waiting one hour. The 16 validation candidates were not scored and 4
confirmation candidates remain sealed. See
`docs/EUR_POST_NEWS_RATES_FX_DISAGREEMENT_V1_RESULT.md`.

The next frozen cross-pair study tests USD/JPY reversal after the Japanese bank
TTM window around 09:55 JST. It uses an immutable Cabinet Office holiday
calendar, completed M15 USD/JPY bars, normalized causal 6J participation, and
paired opposite-direction and delayed-entry controls. See
`docs/USDJPY_TOKYO_FIX_REVERSAL_V1.md`.

V1 was rejected in development. Its 74 events averaged `-0.047409R`, had a
`-0.170077R` median, and were positive 45.95% of the time. Waiting one hour
improved the average to `-0.011694R`, while the opposite direction averaged
`-0.124689R`. The 64 validation candidates were not scored and 60 confirmation
candidates remain sealed. See
`docs/USDJPY_TOKYO_FIX_REVERSAL_V1_RESULT.md`.

The next frozen microstructure study tests whether repeated same-direction 6E
bars with sustained volume but strictly falling price movement per normalized
volume unit predict EUR/USD reversal. Candle direction is explicitly a proxy,
not aggressor-side order flow or CVD. See
`docs/EUR_6E_FALLING_PRICE_IMPACT_REVERSAL_V1.md`.

V1 was rejected in development. Its 668 independent events averaged
`-0.239219R`, had a `-1.110162R` median, and were positive 39.52% of the time.
The same-entry continuation control averaged `-0.179497R`, and delaying the
reversal one hour averaged `-0.134818R`; both were better than the treatment.
The 325 validation candidates were not scored and 290 confirmation candidates
remain sealed. See
`docs/EUR_6E_FALLING_PRICE_IMPACT_REVERSAL_V1_RESULT.md`.

The next frozen microstructure study tests the complementary continuation
question: whether same-direction 6E movement with strictly rising body-per-
volume impact under thin participation predicts EUR/USD continuation. The
available data do not expose depth or aggressor side, so this remains an
explicit candle-direction/volume proxy. See
`docs/EUR_6E_RISING_PRICE_IMPACT_CONTINUATION_V1.md`.

V1 was rejected in development. Its 137 independent events averaged
`-0.133783R`, had a `-1.119658R` median, and were positive 43.07% of the time.
It beat the same-entry reversal (`-0.298600R`) and one-hour-delay continuation
(`-0.261504R`) controls, but relative lift over negative controls is not edge.
The 54 validation candidates were not scored and 66 confirmation candidates
remain sealed. See
`docs/EUR_6E_RISING_PRICE_IMPACT_CONTINUATION_V1_RESULT.md`.

The next frozen lead-lag study tests the causal reverse of the rejected
futures-leads-spot dislocation: whether a standardized EUR/USD spot impulse
under thin 6E participation is followed by 6E futures catch-up. The result is
futures research only and cannot be transferred to OANDA spot execution. See
`docs/EUR_SPOT_LEADS_6E_CATCHUP_V1.md`.

V1 was rejected in development. Only eight independent events qualified; they
averaged `-0.281073R`, had a `-1.039549R` median, and were positive 37.50% of
the time. The opposite control averaged `-0.198637R`, while a one-M15 delay
improved to `-0.040023R`. There were no validation or confirmation candidates.
See `docs/EUR_SPOT_LEADS_6E_CATCHUP_V1_RESULT.md`.

The `MIC-06` spot–6E basis-repair audit is data-blocked. Contract identity,
expiration, raw futures prices, and roll exclusions are available, but the
repository lacks timestamp-valid matched-maturity EUR/USD carry inputs or
observed forward points and synchronized executable quotes for both legs. No
outcomes were scored. See
`docs/EUR_SPOT_6E_BASIS_REPAIR_DATA_AUDIT_V1.md`.

The `MIC-09` forward draft tests whether a first-ready OANDA quote context with
at least `1.13` updates/second but no more than `0.25` pip absolute progress
selects better failed-auction reversals. The activity threshold is the rounded
outcome-blind 80th percentile from 160 pre-cutover independent contexts; those
contexts are excluded from the forward test. See
`docs/EUR_TICK_RATE_STALL_FORWARD_V1.md`.

New ideas are captured without consuming campaign slots in
`docs/SIGNAL_HYPOTHESIS_CATALOG_V1.md`. Catalog entries are not approvals,
experiments, or trading signals.

The quote-pressure confirmation is a governed migration of the trading
agent's predeclared November 5 experiment. Its evidence export contains only
structured, timestamp-valid context facts and `RULE_BASELINE` outcomes. The
campaign verifies the embedded source-contract hash, preserves the original
cutover, and keeps all execution authority disabled:

```bash
python3 ops/research_supervisor.py register-campaign \
  config/campaigns/eur_quote_pressure_reversal_support_forward_v1.json
python3 ops/research_supervisor.py register-batch \
  config/batches/eur_quote_pressure_forward_v1.json
```

## Signal context forensics

The daily `signal-context-forensics` diagnostic reviews every resolved original
failed-auction candidate and strategy-shadow signal using its exact geometry,
keeps those populations and outcome sources separate, removes fixed-horizon overlap, and asks
which timestamp-valid context labels accompanied wins and losses. It covers
session, direction, HTF alignment, candle geometry, spread/ATR, and available
Markov, HMM, and GARCH states. Missing regime history is left missing rather
than reconstructed with hindsight. A preceding daily causal replay can derive
historical regime labels using only completed candles known at each decision;
the derived artifact is explicitly exploratory and does not rewrite immutable
forward evidence. Eligible comparisons share one false-
discovery correction and remain descriptive; a promising slice must become a
new locked forward campaign before it can influence policy. See
`docs/SIGNAL_CONTEXT_FORENSICS.md`.

The first winner-path and causal-transition result found useful cost and path
diagnostics but no FDR-surviving context edge. See
`docs/SIGNAL_WINNER_PATH_AND_TRANSITION_RESULT_2026-11-25.md`.

The companion `exit-management-research` diagnostic performs bar-ordered,
cost-aware break-even and partial-profit comparisons after first reproducing
the stored control outcome. Its frozen method and current decision are recorded
in `docs/EXIT_MANAGEMENT_RESEARCH_V1.md` and
`docs/EXIT_MANAGEMENT_RESEARCH_V1_RESULT_2026-11-25.md`.

The first post-replay confirmation is the research-only London ORB HMM
direction selector. It compares broad causal-HMM direction alignment against
the opposed paired route and deliberately excludes post-hoc regime suffixes.
See `docs/EUR_LONDON_ORB_HMM_DIRECTION_SELECTOR_V1.md`.

## Medium-horizon G10 trend diagnostic

The locked G10 time-series momentum campaign evaluates one weekly 21/63/126-day
trend ensemble across seven liquid USD majors. It is deliberately spot-only and
cannot qualify for downstream use without observed historical financing or
forward points. Reproduce it with the commands in
`docs/G10_TIME_SERIES_MOMENTUM_DIAGNOSTIC.md`. The locked specification failed
dated confirmation and is closed; see `docs/G10_TIME_SERIES_MOMENTUM_RESULT.md`.

## Cross-asset research

`CAMPAIGN_CROSS_ASSET_ETF_TREND_V1` is the first cross-asset campaign. It tests
one monthly long-or-cash twelve-month trend specification across liquid ETFs,
with BIL as cash and explicit asset/class caps. Yahoo adjusted closes are
discovery-only. The primary was positive in every chronological partition and
under 25 bp cost stress, but failed the locked comparison because the
one-month-stale control was stronger. V1 is closed without retuning. Delayed
timing is only a proposed confirmatory lead requiring independent prices and
fresh evidence. See `docs/CROSS_ASSET_ETF_TREND_V1.md` and
`docs/CROSS_ASSET_ETF_TREND_RESULT.md`.

The V2 follow-up is now frozen in
`config/campaigns/cross_asset_etf_delayed_trend_v2.json`. It uses Twelve Data
as the independent split-and-dividend-adjusted source, treats all reused
history as measurement replication only, and writes only post-December-2026
resolved months to an immutable forward ledger. Setup and review boundaries
are documented in `docs/CROSS_ASSET_ETF_DELAYED_TREND_V2.md`. The independent
10 bp and 25 bp source replications passed; V2 remains non-promotable at `0/36`
fresh forward months. See `docs/CROSS_ASSET_ETF_DELAYED_TREND_V2_RESULT.md`.

## FX motif discovery

`FX_MOTIF_DISCOVERY_V1` adds a research-only discovery lane modeled on the
useful parts of the BTC bot's raw-context discovery process while retaining the
FX system's stricter evidence boundary. A credentialed collector first seals a
market-only historical candle export. The research agent then builds
point-in-time M15 features with completed H1/H4/D context, fits deterministic
clusters on the declared development period only, assigns stable machine IDs,
and records the complete planned hypothesis count before any outcomes are
examined.

The initial discovery report is descriptive. It reads zero validation or
holdout outcomes, makes no profitability claim, cannot create a campaign, and
has no downstream or execution authority. Any cluster selected for evaluation
must become a separately reviewed, predeclared experiment using the existing
controls, cost, OOS, dated-confirmation, and false-discovery gates.

The first blind review is frozen in `fx_motif_predeclaration_v1.json`. Its five
descriptive states, exact execution geometry, costs, controls, independence
rules, objective gates, and 15-test Holm family cannot change after outcomes
are seen. Registration itself reads no outcomes and keeps 2023+ sealed.

The frozen development evaluation subsequently tested all 15 primaries and
their controls. None produced positive average net R after the declared
1.9-pip friction, so no hypothesis received validation access. The exact
result is archived in `docs/FX_MOTIF_DEVELOPMENT_RESULT.md`; there was no
retuning.

### Pair-native motif batch

AUD/USD, USD/JPY, and GBP/USD now have their own outcome-blind discovery
contracts over sealed M15/H1/H4/D histories beginning in 2002. Discovery used
2010-2018 only; 2019-2022 validation and 2023+ holdout remained sealed. Three
motifs per pair were chosen from centroid descriptions before outcomes were
read. The batch allocates one third of the 5% familywise error budget to each
pair and applies Holm-Bonferroni within each nine-hypothesis pair family.

All 27 development hypotheses failed after a fixed 2.0-pip cost assumption.
The best average net R was `-0.068R` for AUD/USD, `-0.113R` for USD/JPY, and
`-0.081R` for GBP/USD. No validation or holdout data was opened, no campaign
was created, and no pair received shadow, paper, or live authority. The frozen
design and result are summarized in `docs/PAIR_NATIVE_MOTIF_BATCH_V1.md`.

The bot-side pair exporter continues to supply fresh market-only candles,
spreads, and bid/ask snapshots. That collection is useful for future
predeclared work but does not revive these rejected motifs.

### Portfolio and futures context

`portfolio-opportunity-report` reports raw forward candidate cadence and
trigger-day overlap. Raw candidates are explicitly not treated as validated
edge or qualified trade frequency. Current EUR evidence has abundant raw
events but substantial overlap among objective-level, ORB, VWAP, and trend
pullback families.

`futures-context-status` defines the inert centralized-futures boundary for
CME 6E, 6J, and 6A. True CVD requires aggressor-side centralized trade data;
OANDA quote/tick pressure remains a venue proxy. Until a feed is configured,
the status stays `UNCONFIGURED` and grants no signal or execution authority.

The first activation phase requires only completed CME 6E bars, so EUR/USD
futures context can be evaluated before purchasing or importing 6J and 6A.
The separate order-flow phase additionally requires classified centralized
buy/sell volume. A generic volume column is never accepted as true CVD.

Provider exports stay credential-free. Convert a provider CSV into an
immutable payload and manifest with:

```bash
python3 ops/cme_fx_context_import.py /path/to/6e.csv \
  --output-dir data/external_market_exports \
  --product 6E \
  --provider PROVIDER_NAME \
  --source-symbol PROVIDER_6E_SYMBOL \
  --contract-mode CONTINUOUS \
  --roll-method VOLUME_SWITCH \
  --price-adjustment BACK_ADJUSTED \
  --aggressor-side-method NONE
python3 ops/research_supervisor.py register-market-export \
  data/external_market_exports/<generated-manifest>.manifest.json
python3 ops/research_supervisor.py futures-context-status
```

Required CSV columns are `window_start_utc`, `window_end_utc`, `open`, `high`,
`low`, `close`, `volume`, and `trade_count`. Optional `open_interest`,
`aggressive_buy_volume`, and `aggressive_sell_volume` columns activate their
respective data classes only when complete and correctly labeled.

Databento batch packages can be ingested directly without converting or
altering their DBN source files:

```bash
python3 ops/databento_package_import.py /path/to/GLBX-JOB-ID
python3 ops/research_supervisor.py register-market-export \
  data/external/databento/GLBX-JOB-ID/GLBX-JOB-ID.market.manifest.json
python3 ops/research_supervisor.py futures-context-status
```

The importer verifies every provider checksum, preserves the original support
files, and records non-`available` condition dates as mandatory research
exclusions. A package with declared exclusions can be usable only because the
exclusion list is immutable and enforced by the futures payload contract.
Supported source schemas are one-minute or other OHLCV bars, trades, official
venue statistics, and point-in-time instrument definitions. Each is registered
under a distinct capability; statistics and definitions never imply trade-level
order flow, aggressor classification, or true CVD.

Once bars, official statistics, and point-in-time definitions are available for
`6E`, `6J`, and `6A`, build the causal continuous datasets with:

```bash
python3 ops/databento_continuous_build.py --product all --register
```

Export the latest causal 15-minute participation snapshot from the registered
6E/6J/6A continuous series with:

```bash
python3 ops/cme_forward_context_export.py
```

The atomic JSON pack under `exports/cme_forward_context/latest.json` contains
market context only and grants no downstream execution authority. The receiver
must record first ingestion time and reject stale or retroactive context. The
historical Databento packages do not update themselves; a current data source
is required before this export can accumulate forward evidence.

Incremental CME history can be extended without replacing the original immutable
packages. First inspect the exact missing windows without making an API call:

```bash
python3 ops/databento_incremental_refresh.py plan \
  --product 6E --end 2026-12-15T00:00:00Z
```

Add `--price` to query Databento for the current cost. Pricing never submits a
job. A purchase remains a separate manual action and requires both the explicit
spending switch and a hard cap:

```bash
python3 ops/databento_incremental_refresh.py submit \
  --product 6E --end 2026-12-15T00:00:00Z \
  --max-total-cost-usd 5.00 --submit
```

After the provider jobs complete, download their job IDs and ingest all three
package directories together:

```bash
python3 ops/databento_incremental_refresh.py download \
  GLBX-BARS GLBX-STATS GLBX-DEFS --output-dir ~/Downloads/databento-refresh
python3 ops/databento_incremental_refresh.py ingest \
  ~/Downloads/databento-refresh/GLBX-BARS \
  ~/Downloads/databento-refresh/GLBX-STATS \
  ~/Downloads/databento-refresh/GLBX-DEFS --product 6E
```

Ingest verifies checksums, requires every category to begin exactly where its
previous immutable window ended, rebuilds and registers the causal continuous
series, then rebuilds and registers the daily open-interest state. Overlaps and
gaps are rejected. This workflow is deliberately unscheduled so research
automation can never spend Databento credits unattended.

The versioned builder admits outright futures only, defines CME sessions at
17:00 America/Chicago, selects each target session's contract from the previous
valid completed session's volume leader, and ratio-adjusts rolls using only
prior-session closes. Provider-degraded UTC dates exclude every intersecting
CME session. `6J` OHLC is inverted with high/low swapped so its normalized
orientation matches `USD_JPY`. Outputs are checksum-validated Zstandard Parquet
artifacts and remain research context only.

The first locked use of those datasets tested whether centralized intraday
volume, last-known open interest plus settlement direction, or their
confluence improved one fixed prior-day accepted-breakout/retest setup across
EUR/USD, USD/JPY, and AUD/USD. Run the reproducible development-only evaluator
with:

```bash
python3 ops/futures_context_breakout_retest_research.py
```

All three filters failed. The unfiltered setup averaged `-0.371R`; the least
negative filter, aligned high-volume confirmation, averaged `-0.295R` over 700
events and did not clear the corrected significance or absolute-edge gates.
Validation (2023-2024) and dated confirmation (2025 onward) were not opened.
The exact campaign is parked without retuning and is summarized in
`docs/CME_FUTURES_CONTEXT_BREAKOUT_RETEST_RESULT.md`.

The separately predeclared EUR/USD agent-context diagnostic joined causal 6E
15-minute price, volume, range, and realized-volatility features to 69
independent failed-auction episodes. It failed: calibration worsened versus the
spot-only model, the current feature pack lost to a 24-hour-lagged control, and
the ranked outcome ordering was inverted. It does not justify agent activation
or a live CME subscription. See
`docs/EUR_CME_BAR_CONTEXT_DIAGNOSTIC_RESULT_V1.md` and reproduce with:

```bash
python3 ops/eur_cme_bar_context_diagnostic.py
```

A separately frozen short-horizon campaign tested whether a positive SPY
morning return predicted an executable long return from 15:30 through 15:55.
It failed across development, validation, and dated confirmation: 1,514 trades
could not cover the locked 2 bp per-side cost, and the signal did not beat the
opposite-morning control. It has no Alpaca paper authority and is closed without
retuning. See `docs/SPY_MORNING_MOMENTUM_LAST_HALF_HOUR_RESULT_V1.md`.

The next predeclared short-horizon campaign tests one cross-asset liquidity-
overshoot mechanism instead of another minute-timing variant. It buys the most
negative volatility-normalized five-session move among seven liquid ETFs,
enters at the next open, exits at the third session close, and evaluates 5 and
10 basis points per side against recent-winner, random, SPY, and BIL controls.
The threshold and holding period are frozen with no sweep or automatic paper
authority. See `docs/CROSS_ASSET_SHORT_TERM_REVERSAL_V1.md` and run:

```bash
python3 ops/alpaca_cross_asset_daily_extract.py
python3 ops/cross_asset_short_term_reversal_research.py
```

The locked historical result was a positive but insufficient near-miss. It
produced 378 non-overlapping events at roughly 0.68 per week and positive
excess-BIL averages in every chronological partition, but missed the frozen
positive-rate and significance gates at both cost levels. It is closed without
retuning or paper authority. See
`docs/CROSS_ASSET_SHORT_TERM_REVERSAL_RESULT_V1.md`.

A second, futures-native campaign then tested two mechanisms directly on the
centralized data: participation-shock acceptance continuation and
participation-shock failed-auction reversal. Both used volume at least `1.75x`
and true range at least `1.5x` their prior-only, time-of-day baselines. Neither
survived. Continuation averaged `-0.324R` over 4,573 events and reversal
averaged `-0.295R` over 2,477; both also trailed their paired controls. The
2023+ partitions remain sealed. See
`docs/CME_FUTURES_PARTICIPATION_SHOCK_RESULT.md`.

## FX context discovery

`EUR_USD_CONTEXT_DISCOVERY_V1` is the next outcome-blind discovery lane. It
uses sealed, market-only historical candles for EUR/USD, EUR/GBP, EUR/JPY,
gold, two equity-index proxies, and US/German ten-year bond CFDs. Every context
candle must have completed by the EUR/USD M15 decision time. The committed
contract fixes the source roles, development window, feature names, clustering
budget, and exclusions before any profitability outcome is examined.

Run `context-coverage-audit` after syncing the dedicated historical exports.
The audit counts only the declared development interval and records immutable
source hashes. It cannot evaluate returns, create campaigns, export downstream,
or change paper/live state. Markov and HMM snapshots, partial GARCH history,
and macro artifacts without complete release-lagged point-in-time history are
explicitly excluded from V1 rather than treated as historical context.

Once coverage passes, `context-build-matrix` creates a development-only,
point-in-time feature matrix. `context-discover` fits the frozen deterministic
20-cluster model and reports descriptive centroids only. It assigns no trade
direction, entry, stop, target, or horizon and reads no outcome.

The completed V1 matrix contains 106,426 development decisions and 26 context
features. The frozen 20-cluster run converged without reading outcomes. Its
descriptive review and immutable IDs are recorded in
`docs/FX_CONTEXT_DISCOVERY_V1.md`; the next gate is a small blind human
selection, not automatic outcome evaluation.

## Low-noise research alerts

Set `FX_RESEARCH_DISCORD_WEBHOOK_URL` in the local `.env` to receive alerts only
when an approved campaign crosses its predeclared sample gate, an ingest fails,
or a machine proposal passes deterministic filters and needs human review.
Routine syncs and evaluations stay silent. Successful deliveries are recorded
once in SQLite, so scheduler reruns cannot repeat the same alert. Delivery
failures do not stop research jobs, and notifications grant no authority.

```bash
python3 ops/research_supervisor.py notification-status
```

No command in this repository can place a trade or change another repository's
lifecycle state.

The normal forward data path is incremental: `eur_bot` writes compressed,
market-only packages under `exports/fx_research`, and this repository validates,
copies, and registers them. The importer rejects checksum mismatches, immutable
ID conflicts, stale/gapped packages for testing, and any broker-account field.
The installed one-shot launch agents run both sides every 15 minutes and write
local operational status to `data/eur_research_market_export.json` in the bot
and `data/market_ingest_status.json` plus `data/market_data_status.json` here.

Forward agent evidence follows a separate one-way boundary. `eur_agent`
exports only objective-level episode facts, locked trend/location/range context,
`RULE_BASELINE` outcomes, and deterministic strategy-expansion shadow
events/outcomes. The expansion batch separately evaluates accepted
breakout/retests, ORB reversals, VWAP reclaim, VWAP stretch reversion, and
HTF-aligned trend pullbacks. A separate one-slot confirmatory batch evaluates
prior-week/month failed auctions under the locked V2 shadow specification.
LLM prompts, rationales, memory, provider data,
credentials, account state, and order state are rejected. Outcome sources remain
separate. The exporter and importer run as short one-shot launch agents every
15 minutes; `state = not running` with exit code 0 is normal between runs.

Campaigns are immutable drafts first. Approval requires the exact displayed
payload hash, a named human operator, and a reason. Approval seals the
experiment specification and controls but still does not run the experiment or
grant any downstream authority.

The experiment runner fails closed unless the campaign is approved and all
required data classes are available. Confirmatory evidence begins strictly
after the human approval timestamp, so previously observed outcomes can test
plumbing but cannot count toward the result. It keeps abstention
counterfactuals and shadow actions in separate cohorts, takes only the first
eligible baseline outcome per independent episode, and records immutable runs
and findings. Reaching a sample gate produces a human-review state only; it
cannot promote a hypothesis or affect a trading system.
For strategy-shadow campaigns, distinct event IDs are not automatically
independent. The evaluator keeps only the first event in each non-overlapping
fixed outcome horizon, separately by outcome source and cohort, so overlapping
signals cannot inflate the effective sample size.

The London ORB V3 confirmation is a single predeclared paired experiment. It
compares the first failed-break reversal of each London trading day with a
breakout-direction control from the identical trigger. Its first review is
fixed at 30 resolved pairs and additionally requires positive treatment net R,
positive paired lift, at least 44% positive outcomes, and positive average net
R in both chronological halves. Prior broad-ORB outcomes cannot qualify.

The Asia ORB V1 confirmation applies the same paired research design to the
Tokyo 09:00 local opening range. It has independent setup IDs, a Tokyo-local
daily first-event lock, and its own 30-pair review gate. Asia evidence cannot be
pooled with London evidence, and neither campaign can activate execution.

The governed EUR/USD batch retains its original three-slot boundary and contains three explicitly approved campaigns,
each accruing only evidence observed after its own approval timestamp:

- trend alignment, objective location, and reward room;
- decision spread relative to the prior 96 completed M15 bars; and
- first-touch versus repeat-touch objective-level history.

The exact specifications live under `config/campaigns/`. The original
literature-replication batch contains the published G10 MOM(1,1)
cross-sectional currency momentum specification. That campaign is parked,
without deleting its immutable history, because a complete historical
financing or forward-point panel is unavailable. MOM(6,1) and MOM(12,1) remain
descriptive only and cannot qualify.

The one-campaign AUD/USD pair-native batch in
`config/batches/audusd_pair_native_v1.json` preserves a proposed
daylight-saving-aware Sydney opening-range failed-auction specification. A
cross-repository audit performed before any evidence was ingested found that
the EUR bot had already rejected the same underlying AUD/USD Asia-range
failed-break mechanism on deep history. The research-agent campaign is
therefore parked without evaluation or parameter adjustment. It does not
consume active global capacity and has no downstream or order authority.

The separate China-proxy campaign in
`config/batches/audusd_china_proxy_v1.json` predeclared one exact AUD/USD-
USD/CNH Asia lead-lag rule before historical outcomes were inspected. The
locked evaluation produced 1,329 independent development events with
`-0.242634R` average net return and 337 dated-confirmation events with
`-0.241608R` average net return. It was parked without retuning. The immutable
campaign event preserves the exact payload hash and result summary; it consumes
no active campaign capacity and has no downstream or order authority.

The official-positioning campaign in
`config/campaigns/cftc_tff_fx_crowding_reversal_v1.json` is one frozen
development-only test of newly re-armed CFTC leveraged-money extremes in EUR,
JPY, and AUD futures. It applies a conservative eight-day publication lag,
prior-only z-scores, non-overlapping daily holding windows, fixed ATR geometry,
two controls, and Holm-Bonferroni correction across the three pairs. Validation
and holdout remain sealed unless development survives and a human explicitly
opens the next stage. See `docs/CFTC_TFF_FX_CROWDING_CAMPAIGN.md`.

The locked development run produced no survivors. USD/JPY was promising but
underpowered at 14 independent episodes and failed its worst-year and
familywise-significance gates; EUR/USD was near flat and lost to the shifted
control; AUD/USD was negative. Validation and holdout stayed sealed. See
`docs/CFTC_TFF_FX_CROWDING_RESULT.md`.

Refresh the official public positioning file and run the locked development
stage with:

```bash
python3 ops/cftc_tff_fx_extract.py \
  --contract config/cftc_tff_fx_positioning_data_contract.json \
  --output data/external/cftc/tff_fx_positioning.csv.gz \
  --summary data/external/cftc/tff_fx_positioning.summary.json
python3 ops/cftc_tff_positioning_research.py
```

Each batch uses its own locked Holm-Bonferroni familywise-error budget. No
campaign can promote itself or affect a downstream system.

The governed active-set cap is ten unique, approved batch members. The
compressed Asia-range London breakout continuation and paired London ORB V3
confirmation occupy governed slots. Approved campaigns outside a registered
batch remain visible but inactive: they are excluded from scheduled evaluation
until a human assigns a governed slot. Mature negative campaigns are parked and
stop consuming capacity while their immutable history remains available.

`CAMPAIGN_EUR_PRIOR_WEEK_MONTH_FAILED_AUCTION_V1` counts only completed
M15 events observed strictly after human approval, enters at the next M15 open
with observed spread, uses a signal-extreme-plus-buffer stop, a `1.5R` target,
and a 16-bar horizon. Prior-week and prior-month levels remain separately
reported, but their descriptive splits cannot be promoted independently. The
campaign requires 30 resolved independent events and positive average net R
before human review; it cannot retune itself or activate downstream behavior.

Campaign 4's market input follows `config/g10_literature_panel_contract.json`.
Each currency is imported as an immutable monthly panel using normalized USD
quotes, observed one-month forward points or observed historical financing,
and historical bid/ask transaction costs. The importer independently recomputes
gross and net excess returns. Spot-only panels, inferred or zero-filled
financing, incomplete currency coverage, and fewer than 192 common months remain
blocked. Use `literature-panel-status` to see the exact coverage shortfall.
Use `financing-source-status` to inspect the upstream source-acquisition gate.
Its committed catalog distinguishes spot-only, current-only, benchmark-only,
unacquired licensed, and complete acquired sources. Discovering a paper or a
replication workbook does not unlock the campaign by itself.

## Governed autonomy

The automation policy permits at most ten distinct approved campaigns across
all immutable batches. The cap is enforced globally when batches are registered
or extended. Parked campaigns, approved campaigns without batch membership,
and duplicate immutable memberships do not consume active capacity. Scheduled
evaluation uses the same approved batch-member set as slot accounting, so an
unbatched approval cannot bypass the cap. Evidence
ingestion checks whether a predeclared sample gate has just been crossed, and a
daily local job refreshes all active governed evaluations at 17:00. Repeated ingests
with no new immutable evidence manifest skip evaluation work. Approved campaigns
whose data is incomplete are explicitly skipped as `BLOCKED_DATA_READINESS`, so
one unavailable literature dataset cannot disrupt the existing forward campaigns.
Sample sufficiency and success criteria are reported separately. A campaign
that reaches its locked treatment and comparator counts becomes ready for human
review whether it passes or fails the directional performance gates; mature
negative results can no longer remain in accrual indefinitely.

Once per week while the FX market is closed, a bounded Anthropic Sonnet call
may draft at most three hypotheses. It receives the registry, available data
classes, and sealed campaign specifications, but never findings, net R, or
hidden holdouts. Deterministic filters reject duplicates and proposals that
need unavailable data. Survivors enter only `PROPOSED`; they cannot create a
campaign, approve themselves, export downstream, or place an order.
The proposer also pauses without making a provider call whenever three
machine-authored proposals are already awaiting human review.

Copy `.env.example` to `.env` and set `FX_RESEARCH_ANTHROPIC_API_KEY` before
enabling the optional weekly proposal job. This credential is kept separate
from the EUR trading agent. All routine ingestion and evaluation remains
model-free and consumes no provider tokens.

Import immutable, checksummed locked-research results from the EUR/USD bot:

```bash
python3 ops/research_supervisor.py sync-research-results
python3 ops/research_supervisor.py research-result-status
```

Imported results are historical research evidence only. They cannot approve a
campaign, activate a downstream profile, or grant order authority.

## Universal family meta-label study

`python3 ops/research_supervisor.py family-meta-label-study` validates the
immutable EUR bot family-outcome export and tests whether shared point-in-time
context adds discrimination beyond family/setup identity. It uses corrected
non-overlapping events, per-family chronological splits, and a sealed final
slice. The command is research-only and cannot alter lifecycle or execution.

## Campaign review and strategy coverage

Campaigns that reach their locked development gate still require an immutable
human review. A `CONTINUE_CONFIRMATORY` decision freezes a new timestamp
cutover; only decisions strictly after that cutover count in the confirmation
epoch. The review cannot promote a strategy or grant downstream authority.

```bash
python3 ops/research_supervisor.py review-campaign <campaign-id> \
  --decision CONTINUE_CONFIRMATORY \
  --reviewed-by <operator> \
  --reason <reason>
python3 ops/research_supervisor.py strategy-coverage --no-write
```

`strategy-coverage` joins the EUR/USD family registry, broad validation,
active exact profiles, research campaigns, portfolio cadence, and execution
contract into one reporting-only inventory. Unmapped families and campaigns
remain explicit so proposal documents cannot make existing research disappear.

For unattended reconciliation, install
`ops/com.camcam.fx-research-agent.result-reconciliation.plist.example` as a
LaunchAgent. It watches the bot's result-export directory for immediate imports
and also runs at 17:05 local time as a daily fallback. Normal and unchanged
syncs are silent; rejected or conflicting packages use the existing low-noise
Discord ingest-failure notification path.

