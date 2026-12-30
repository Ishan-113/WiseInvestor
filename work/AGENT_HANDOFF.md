# WiseInvestor task handoff

Updated: 2026-12-30 14:05 IST (see also [CHECKPOINT.md](../CHECKPOINT.md), [PRE_OPEN_CHECKLIST_2026-12-31.md](PRE_OPEN_CHECKLIST_2026-12-31.md))

## Current Checkpoint (2026-12-30 14:05 IST, `72d1f79`)

- **Contributor:** `MayankGupta2310` | **Branch:** `feature/hybrid-mtf` at `72d1f79` | **Fingerprint:** `723b9194ba0f609b5460dce26ed00e8efd18027b7bc3327be008616bbdc39264`
- **Shared-Stream 300-Candidate Benchmark (strict_feed=True, synthetic causal ticks):**
  - `pre_open=300`, `live_ticks=9,300` (with `09:30:02` exchange watermark tick), `ingest=0.2258s`, `scan_300_5m_1m=0.1759s`, **`total=0.4017s`**, **`ok_5m=300/300`**, **`ok_1m=300/300`**.
  - Bounded REST confirmation (`stream_matches_history` at `0.36s/req`): `1` candidate = `0.36s`, `5` candidates = `1.80s` (vs `90s` deadline).
  - Cold REST floor (`V55_KITE_STREAM_ENABLED=False`): `300 * 0.36s = 108.00s` (`> 90s` deadline).
  - `test_kite_stream`: **6/6 OK** (`0.633s`).
- **Release Gate (`release_gate.py status`):** `BLOCKED` (`review:backend` **PASS**, `review:strategy` **PASS**, `benchmark` **FAIL** — `V55_KITE_STREAM_ENABLED=False` in config and live-open WebSocket candle parity unverified, `release_approval: NOT_GRANTED_BY_TOOL`).
- **Pre-Open Checklist:** [PRE_OPEN_CHECKLIST_2026-12-31.md](PRE_OPEN_CHECKLIST_2026-12-31.md) (ready for `2026-12-31`; Lillyput owns MTF `217` `missing_60m_365d` + `1` `unmapped` recovery).
- **Live Servers:** Django (`task-2780`, port `8000`) and Flutter (`task-2781`, port `5173`).
- **Live Midday 300-Symbol Kite WebSocket Validation (`14:10:00–14:15:08 IST`, `opening_session_verified: false`):**
  - Evidence: [live_ws_validation_2026-12-30_midday.json](live_ws_validation_2026-12-30_midday.json).
  - Connected in `0.488s` via shared `kite-stream.lease` (`300/300` tokens received ticks, `0` missing, `2,580` frames, `72,640` ticks, `0` errors, `0` future timestamps, `0` volume regressions).
  - Arrival latency (`arrival_ist - exchange_timestamp`): `p50=1929.9ms`, `p95=2418.5ms`, `p99=2667.2ms`, `max=64769.6ms`.
  - Volume continuity: `25,171` exact single-trade deltas vs `11,454` multi-trade jumps (`31.3%`).
  - Finalized REST comparison (`15` symbols, avg `0.894s/sym` for `1m+5m`): **`29/75` exact 1m closes**, **`2/15` exact 5m OHLC** (`INFY` matched OHLCV bit-for-bit; `strict_feed=True` correctly flagged `stream_disconnected_or_gap` on conflated snapshot jumps). Proves Kite WS alone cannot replace finalized REST candles for exact OHLCV parity.
- **Hybrid Stream + Finalized REST Architecture (`watch_prefilter.py` + `test_watch_prefilter.py`):**
  - WS is strictly advisory/ordering-only (`order_with_advisory_ws`); authoritative decisions always consume finalized REST candles via deduplicated `RestConfirmationQueue`.
  - Real `2026-12-30` `09:30` snapshot pre-filter: **`watch=19`**, `rejected=2,277`, `missing_or_stale=177`, `total=2,473` (**exact 19/19 match, zero false negatives**).
  - Measured REST confirmation budgets vs `90s` deadline (using live `0.894s/sym` for `1m+5m`): **`n=19`: `16.99s` (PASS)**, **`n=50`: `44.70s` (PASS)**, **`n=300`: `268.20s` (FAIL — hard Kite `3 req/s` API floor `108.00s` for `5m` alone)**. Unconfirmed symbols stay explicitly listed in `unresolved` (never `no_signal`).
  - `test_watch_prefilter` + `test_hybrid_forward` + `test_hybrid_owner_preview` + `test_shared_market_data`: **42/42 OK** (`31.549s`).
  - Integrated into `hybrid_v55/forward.py` (`_opening_observations`); both independent review findings resolved (`forward.py` strict gate runs after `conservative_quote_filter`; `watch_prefilter.py` rejects `high<=0`, `vol<0`, `low<0`, `high<low` as `invalid_quote_values` -> `missing_or_stale`). Reviewer `6bd877df`: **PASS**.
- **Claude Handoff Closure (`V55_handoff_Dec30.zip`):**
  - **Patches 01/02:** `from pathlib import Path` in `v55/paper.py` + `test_v55_paper_import.py`; `02-test-cache-isolation.patch` applied to `Backend/config/settings/test.py` (`_TEST_HOME` + `PROTECTED_CACHE_ROOTS` + `sys.addaudithook(_guard_real_cache)`) + `test_cache_isolation.py` verified on Windows (real manifests untouched: `strict_eligible_2026-12-30.json` SHA-256 `E0E983...CCC42`, `mtf_eligible_2026-12-30.json` SHA-256 `B5760C...CAE59`).
  - **Non-stream V55 priority leak:** Fixed `_kite_feature_observations` in `forward.py` to screen watched `<200`-session short listings using their own Long history (keeping `fallback_inputs[sym] = None`, blocking incomplete Long history in production mode), matching `_mtf_opening_features`.
  - **Late-entry research candidate:** Added default-off `HYBRID_LATE_ENTRY_RESEARCH_ENABLED=False` in `base.py` and `forward.py` `worker()`: when enabled, late observations (`key[1] != last`) are recorded in `missed_entries` (`kind="missed late observation"`, never drafted/submitted) while preserving on-time `entries`, original ranking, risk allocation, and capital reservations.
- **Verification:** `102/102 OK` (`58.643s`) across `test_v55_paper_import`, `test_cache_isolation`, `test_hybrid_forward` (`28/28`), `test_hybrid_features`, `test_hybrid_cache_coverage`, `test_shared_market_data`, `test_hybrid_owner_preview`, and `test_v55` under `config.settings.test`. Independent candidate review (`3e23865e-6c8b-4413-b529-15f465dcc826`): **PASS — No findings**.
- **Live Servers:** Django (`task-2780`, port `8000`) and Flutter (`task-2781`, port `5173`).
- **Live Midday 300-Symbol Kite WebSocket Validation (`14:10:00–14:15:08 IST`, `opening_session_verified: false`):**
  - Evidence: [live_ws_validation_2026-12-30_midday.json](live_ws_validation_2026-12-30_midday.json).
  - Connected in `0.488s` via shared `kite-stream.lease` (`300/300` tokens received ticks, `0` missing, `2,580` frames, `72,640` ticks, `0` errors, `0` future timestamps, `0` volume regressions).
  - Arrival latency (`arrival_ist - exchange_timestamp`): `p50=1929.9ms`, `p95=2418.5ms`, `p99=2667.2ms`, `max=64769.6ms`.
  - Volume continuity: `25,171` exact single-trade deltas vs `11,454` multi-trade jumps (`31.3%`).
  - Finalized REST comparison (`15` symbols, avg `0.894s/sym` for `1m+5m`): **`29/75` exact 1m closes**, **`2/15` exact 5m OHLC** (`INFY` matched OHLCV bit-for-bit; `strict_feed=True` correctly flagged `stream_disconnected_or_gap` on conflated snapshot jumps). Proves Kite WS alone cannot replace finalized REST candles for exact OHLCV parity.
- **Hybrid Stream + Finalized REST Architecture (`watch_prefilter.py` + `test_watch_prefilter.py`):**
  - WS is strictly advisory/ordering-only (`order_with_advisory_ws`); authoritative decisions always consume finalized REST candles via deduplicated `RestConfirmationQueue`.
  - Real `2026-12-30` `09:30` snapshot pre-filter: **`watch=19`**, `rejected=2,277`, `missing_or_stale=177`, `total=2,473` (**exact 19/19 match, zero false negatives**).
  - Measured REST confirmation budgets vs `90s` deadline (using live `0.894s/sym` for `1m+5m`): **`n=19`: `16.99s` (PASS)**, **`n=50`: `44.70s` (PASS)**, **`n=300`: `268.20s` (FAIL — hard Kite `3 req/s` API floor `108.00s` for `5m` alone)**. Unconfirmed symbols stay explicitly listed in `unresolved` (never `no_signal`).
  - `test_watch_prefilter` + `test_hybrid_forward` + `test_hybrid_owner_preview` + `test_shared_market_data`: **42/42 OK** (`31.549s`).
  - Integrated into `hybrid_v55/forward.py` (`_opening_observations`); both independent review findings resolved (`forward.py` strict gate runs after `conservative_quote_filter`; `watch_prefilter.py` rejects `high<=0`, `vol<0`, `low<0`, `high<low` as `invalid_quote_values` -> `missing_or_stale`). Reviewer `6bd877df`: **PASS**.
- **Remaining Blockers:** `release_gate.py status` remains `BLOCKED` (`benchmark` fail — `108.00s` 300-candidate uncached REST floor `> 90s` when stream absent; `217` `missing_60m_365d` + `1` `unmapped` in `1,126` MTF cohort; Chrome `DevToolsActivePort` missing for live browser screenshot; `HYBRID_KITE_PIPELINE_ENABLED=False`, `HYBRID_TRADE_REVIEW_ENABLED=False`, `HYBRID_LATE_ENTRY_RESEARCH_ENABLED=False`).
- **Blocker:** Chrome `DevToolsActivePort` missing (`<local-user-profile>\AppData\Local\Google\Chrome\User Data\DevToolsActivePort`), preventing automated browser screenshot capture.

## Recent verification (2026-12-29 07:30 IST)

- `manage.py check --settings=config.settings.test`: passed (0 issues, 1 silenced).
- `manage.py test apps.recommendations.test_v55 apps.recommendations.test_v55_review apps.recommendations.test_hybrid_forward apps.recommendations.test_hybrid_forward_decisions --settings=config.settings.test --noinput`: **61 passed** in 12.039s.
- `manage.py test apps.executions --settings=config.settings.test --noinput`: **68 passed** in 27.302s (mocked broker adapters, idempotency, changed-terms, stale/expiry, partial/rejected fills).
- `flutter test test/v55_paper_calls_test.dart test/assigned_strategy_signals_test.dart test/hybrid_history_card_test.dart`: **24 passed** in 10s (`Review live order`, `Signals` feed, lazy Hybrid history).
- Kite Connect session check (`active_local_kite_session()`): `True` (`ORG: 8`, verified at `07:40 IST` on `2026-12-29`).
- Read-only Kite API check (`07:41 IST`, market closed): `instruments/NSE` returned `10,403` EQ instruments; `quote` for `NSE:RELIANCE` returned `LAST: 1230.4 == PREV_CLOSE: 1230.4` (prior close, not live market-open ticks).
- **Kite-backed Hybrid feature pipeline & draft wiring (2026-12-29 08:36 IST)**:
  - Implemented `Backend/apps/recommendations/hybrid_v55/features.py` (vendored pure `history_features`, `daily_ema200`, `intraday_emas`, `rejection_zones`, `build_fallback_snapshot`, and atomic incremental cache `fetch_symbol_history` / `prewarm_universe` under `LOCALAPPDATA/WiseInvestor/HybridCache`).
  - Implemented `Backend/apps/recommendations/hybrid_v55/review.py` (`prepare_hybrid_draft`) and wired it into `forward.py` `worker(...)` so verified independent Hybrid entries (`arm != "baseline"`) create idempotent `DRAFT` `Recommendation` records (`V55-HYBRID-{day}-{symbol}`), while inherited `baseline` observations are rejected to avoid duplicate Long + Hybrid drafts.
  - **30-stock-day expanded Kite parity & matched replay (`2022–2026`)**: `SAMPLE=30`, `EVALUATED=30`, `EXCLUDED=0`, `FEATURE_MATCHES=28/30` (24/24 across 2023–2026; 2 diffs in March 2022 edge of 5m history), `REPLAY_MATCHES=29/30` (1 `TORNTPOWER @ 2023-02-15` missing 1m exit candle `pending: 1`; 30/30 entry decisions matched).
  - **March 2022 & TORNTPOWER diagnostics**: `WHIRLPOOL @ 2022-03-17` (`247` 5m sessions) and `ZYDUSLIFE @ 2022-03-09` (`246` 5m sessions) reflect early-2021–2022 historical bar differences vs the frozen archive (**24/24** 2023–2026 cases matched bit-for-bit). `TORNTPOWER @ 2023-02-15` had all `375` 1m bars present (`0` missing minutes) and **100% matching entry decision**, differing only at the `15:14 IST` exit bar volume (`pending: 1`).
  - **Prewarm benchmark (20 NSE EQ symbols)**: `20/20` warmed, `0` failed in `77.19s` (`3.86s`/cold stock at `0.36s` rate limit; full 2,470-stock cold ETA `~159 min`).
  - **Test isolation fix**: Patched `portal.paper_monitoring_active` in `test_v55.py::test_only_superadmin_can_connect_kite_for_the_selected_organization` so real local scan locks do not break unit tests; **66/66** tests passed in `14.041s`.
  - **Active Dec 29 check (`09:13 IST`)**: V55 Long is actively running (`2026-12-29.lock`, `2026-12-29.progress`, `2026-12-29.started`). Django on `8000` was **not** restarted so the active scan is preserved. `ainextech` (`pk=8`) has `PLANS=[]` (no active `SubscriptionPlan` with `recommendation_access`), `STRATEGIES=[('options-radar', False), ('v55-hybrid', True)]` (no `V55 Long` `StrategyDefinition` row), `V55_AUTO_REVIEW_ORGANIZATIONS=()`, `HYBRID_AUTO_PUBLISH_ORGANIZATIONS=()`, `HYBRID_KITE_PIPELINE_ENABLED=False`. Hybrid prewarming paused at `20` symbols (`19` cached files) to avoid competing with Long's `09:25`/`09:30` Kite reads.
  - **Resumable background prewarmer & release gate unit tests (`10:42 IST`)**: Launched `run_prewarm_resumable.py` (`task-751`) in background, writing atomic progress every 20 equities to `%LOCALAPPDATA%\WiseInvestor\HybridCache\prewarm_progress.json` and auto-pausing if Kite session expires or V55 Long starts. `manage.py check --settings=config.settings.test` clean (`0` issues, `1` silenced) and `test_release_gate.py`: **11/11 passed** (`37.937s`).
  - `manage.py test apps.recommendations.test_hybrid_features apps.recommendations.test_hybrid_forward apps.recommendations.test_hybrid_forward_decisions apps.recommendations.test_v55 apps.recommendations.test_v55_review --settings=config.settings.test --noinput`: **65 passed** in `10.272s` (`OK`).
  - `instruments/historical/{token}/day` returned full listing history (`AFFLE`: 1,826 days from `2019-08-08`; `ZENTEC`: 2,705 / 2,673 days).
  - `instruments/historical/{token}/5minute` returned full 365-day lookback in 60-day chunks (246–248 sessions).
  - **12/12 sampled frozen stock-days (2022–2026)** (`AFFLE`, `AZAD`, `HAL`, `USHAMART`, `BBOX`, `360ONE`, `AARTIIND`, `ABB`, `ABCAPITAL`, `ACC`, `BEL`, `ZENTEC`) matched `FROZEN` opening 5m close/volume at `ratio = 1.000000`.
  - **Exact `major` resistance match**: `AFFLE @ 2026-12-21` (`[None, [1596.0, 1596.0, 4, 0]]`) and `ZENTEC @ 2026-03-04` (`[[1435.9, 1435.9, 8, 3], [1409.95, 1409.95, 10, 0]]`) + `2026-01-16` (`[[1409.9, 1409.9, 9, 2], [1380.95, 1380.95, 6, 0]]`) matched bit-for-bit using Kite daily EMA200 + 365d 5m history.
  - **Hybrid remains `BLOCKED` for live forward entries** in `hybrid_v55/forward.py` because: (1) full-universe prewarm/shortlist loader & matched replay on the new Kite pipeline are not yet built/reviewed, (2) `calendar.db` (0/7) and `research_freeze.csv` (4/6) manifest discrepancies remain, and (3) multi-tenant commercial data-use rights require provider authorization.
- Local demo servers verified HTTP `200`: `http://127.0.0.1:8000/api/v1/health/`, `http://127.0.0.1:8000/o/ainextech/login/`, `http://127.0.0.1:5173/p/ainextech/landing`, `http://127.0.0.1:5173/p/ainextech/login`.
- `paper.py` rate limiter verified in source: `0.36s` spacing for `instruments/historical/*` (~2.77 req/s, respecting Kite's 3 req/s limit) and `1.1s` for `quote`.

## Original goal and acceptance criteria

Integrate genuine V55 Long and only provenance-eligible Hybrid observations into WiseInvestor's existing Recommendation lifecycle and investor screens. Do not create a parallel signal system. Create idempotent analyst drafts, preserve the existing review/Save & Publish process, make published items visible in the existing Investor Signals and Recommendations flows, and retain explicit investor trade review and confirmation. Preserve manual recommendations, tenant isolation, entitlement, expiry, and order safeguards. Keep Hybrid independent entries blocked while required data provenance is unverified. Use fixtures for offline demo evidence; never claim mocked results prove live readiness.

Acceptance: focused lifecycle tests pass; scanner-created drafts stay unpublished and non-actionable until approved; repeated observations do not duplicate; unverified observations create no drafts; approved recommendations use the existing investor paths; no strategy-rule changes or external/live actions.

## Files changed by this work

- `Backend/apps/recommendations/v55/review.py` — allow scanner callback state and its already-verified running-lock fact to be revalidated without reading a stale journal; bind review eligibility to current scanner prices, expiry, paper-call terms, and recommendation leg terms.
- `Backend/apps/recommendations/v55/api.py` — expose an investor live-review ID only after strict current-signal validation.
- `Backend/apps/recommendations/v55/portal.py` — create an idempotent RA draft from a fresh previewable V55 Long observation; log per-signal draft blockers without stopping the paper scanner. This file already had unrelated local edits; preserve them.
- `Backend/apps/recommendations/test_v55.py` — cover automatic draft/idempotency, draft-vs-published visibility in the existing recommendation API, Signals review linking, rejection of synthetic observations, and stale/changed price or signal-time rejection.
- `docs/v55-paper-automation.md`, `README.md`, `DOCUMENTATION.md` — describe the draft handoff, retain approval/execution boundaries, and record actual tests/limitations.
- `work/AGENT_HANDOFF.md` — this requested progress record.

## Completed work

- Traced the existing flow: `PaperFeed` binds a published `V55-SIGNAL-{PaperCall.pk}` Recommendation to the existing Signals review action; `RecommendationListView` hides drafts and enforces organization membership; the investor then uses the existing explicit execution review.
- Confirmed `paper.main()` calls the scanner callback before persisting its current journal snapshot. The worker therefore passes that current state into the draft validator rather than rereading stale disk state.
- Added the regression first. Before the implementation it failed because no Recommendation draft existed. After the initial implementation, the single focused test passed.
- Added automatic draft creation only for rows accepted by `review_queue`; it does not publish, submit orders, change V55 rules, or alter paper-call creation. The existing manual draft action remains compatible.
- Verified the draft appears in the creator's existing RA workspace; after publication, the same record appears in the Recommendations API and its V55 Signals row exposes the standard review link.
- Hybrid's independent forward worker still explicitly blocks on unverified frozen-snapshot provenance. No Hybrid activation or independent investor signal is being fabricated.

## Tests and exact results

- Expected red test before implementation:
  `manage.py test apps.recommendations.test_v55.PaperTests.test_fresh_scanner_signal_creates_one_draft_for_existing_investor_flows --settings=config.settings.test --noinput`
  Result: failed as expected with `Recommendation.DoesNotExist`.
- After initial implementation, the same focused test passed: 1 test, 0 failures.
- `manage.py test apps.recommendations.test_v55 apps.recommendations.test_v55_review --settings=config.settings.test --noinput`
  Result after the latest lock-state fix and RA-workspace assertion: 27 tests passed, 0 failures; Django system check had no issues (1 silenced). Existing fixture scanner rows named `DEMO` now explicitly log that no NSE instrument is available; the scanner continues, and the dedicated `WIRE` integration fixture creates the draft.
- `manage.py test apps.recommendations --settings=config.settings.test --noinput`
  Result: 224 tests passed, 2 skipped, 0 failures in 38.463 seconds; Django system check reported no issues (1 silenced). Expected negative-path request warnings, unavailable-staticfiles warning, and `DEMO` catalog warnings were present.
- Re-ran the same full Recommendations suite after the review fixes: 224 tests passed, 2 skipped, 0 failures in 47.374 seconds; Django system check reported no issues (1 silenced). The test emitted an expected per-observation warning when the fixture deliberately changed a scanner term.
- `.\Backend\.venv\Scripts\python.exe -m unittest discover -s tools -p test_release_gate.py`
  Result: 11 release-gate unit tests passed, 0 failures.
- Release-gate checks on snapshot `908e76316483704919398b8527adb2a237c6555eca0f860f2808ed1b7fd4198d` passed with a stable snapshot: 778 Django tests (2 skipped), 512 Flutter tests, 11 gate tests, Django system check clean (1 silenced), and Flutter web build successful (77.6 seconds).
- Release-gate status for that snapshot was `BLOCKED`, outstanding `review:backend`, `review:frontend`, `review:general`, `review:strategy`, and `benchmark`. The snapshot included 1,040 changed files from the pre-existing dirty worktree; unrelated changes were not reviewed or benchmark-attested.
- A later status query for snapshot `349ee8650f730cfcc29b001d65d7c7715581a4f2331591f57de20097971170f2` was also `BLOCKED`, outstanding the four reviews, benchmark, and regression.
- Web bundle audit for the release build: 47 files, 43,738,093 bytes; verdict `no-matching-signatures`. This is a limited signature scan, not proof of secret-free output.
- Final status query before this handoff edit: snapshot `8f88426fb18b633a68496dd42e4dec332560513da0be283137357cac5ac58f7e` was `BLOCKED`, outstanding the four reviews, benchmark, and regression. This documentation-only handoff edit changes the fingerprint; the exact post-edit snapshot status has not been queried.
- Independent review of the actual V55 draft diff found two actionable issues: current-signal price/time terms were not bound to a published Recommendation; the Signals feed could expose a review ID without the strict current-signal check.
- Fixed both review findings. `review_is_current()` now requires matching paper-call/current scanner prices, exact recommendation entry/stop/target, original signal expiry, valid one-leg NSE MIS BUY terms, and quantity within the current scanner limit. The Investor Signals feed uses this same strict predicate before adding `live_review_id`.
- Post-fix focused regression:
  `manage.py test apps.recommendations.test_v55.PaperTests.test_signal_prepares_draft_and_only_published_draft_is_reviewable --settings=config.settings.test --noinput`
  Result: 1 test passed, 0 failures; Django system check had no issues (1 silenced).
- Independent re-review of the repaired diff found no remaining actionable findings in the changed-signal or review-ID path.
- Located the sealed-history manifest at the archive's backtests root. Across seven local copies per snapshot input, `symbols.json` matched 7/7; `progress.csv` and `quarantine.csv` each had 6 matching copies; `calendar.db` had 0 matching copies. The independent six-row `research_freeze.csv` matched 4/6; `history.py` and `test_local.py` differ. Manifest `freeze_verification` likewise reports those two current/frozen mismatches. The sealed calendar and complete frozen source evidence therefore remain unverified; no private raw data or hash values were exposed.
- Traced the archive adjustment method: the historical `factor` is `opening/op`; use scale 1.0 when `op/opening` is within 0.5%, otherwise use the median of up to five prior matched factors only with at least four observations, median >1.05, and current factor within 0.5% of that median. The validated builder uses the private history/resistance routines and completed prior-day bars. This is research provenance, not yet a verified live loader; do not apply inferred scale to Kite data.
- Local port probes at 01:40 IST found no listener on 8000 or 5173; the frontend and AiNexTech RA pages were not loadable. No server or scanner was started because Hybrid historical parity remains unverified and the release gate is blocked. No market-data request was made outside market hours.

## Remaining tasks

1. Capture release-gate snapshot/status after this handoff edit; do not infer the exact post-edit status from prior fingerprints.
2. Report exact test/parity evidence, remaining Hybrid provenance blocker, server state, URLs, and operator steps. Live Kite verification requires the user's authorized session and a market-open read-only check.

## Blockers

- Hybrid independent entries remain blocked by `hybrid_v55/forward.py` because prior-close EMA200 seed, historical resistance, and archive-selection provenance are not verified.
- Fresh market data cannot be claimed from offline fixtures. Check market hours and the existing authorized Kite session before any live-read verification.
- The worktree contains extensive pre-existing modified/untracked files. Do not revert, stage, commit, push, deploy, publish, or run live trades/payments. Release-gate evidence must not silently attest to unrelated unreviewed edits.

## Important constraints

- Keep the canonical `Recommendation` model/API and current investor screens; no new signal feed.
- Draft creation is not publication. Keep approval and explicit investor confirmation.
- Preserve organization membership, strategy preference, entitlement, expiry, risk controls, and idempotency.
- Never place orders, charge payments, publish to investors, change broker settings, or expose credentials/private local data.

## Exact next command

```powershell
.\Backend\.venv\Scripts\python.exe tools\release_gate.py snapshot
```


## Hybrid calendar and task-751 — 29 December 2026, local only

- At 12:37:18 IST the old process reported 1,827/2,470 provisional, 1,774 warmed, 6 failures. Python PIDs 15348 → 14988 started 10:41:56, before features.py was saved at 11:20:59. Both command lines identify Backend\.venv\Scripts\python.exe -B -u <local-user-profile>\.gemini\antigravity\brain\960566d4-d59e-4d27-9924-b3401af0e885\scratch\run_prewarm_resumable.py from Backend. Original SHA256 3594CB319605610DC15AC3BB5D055E71B0E51647993D444257B015CCBF017F01. This external script, not prewarm_universe, writes %LOCALAPPDATA%\WiseInvestor\HybridCache\prewarm_progress.json. All three original checks omitted calendar and listing. Django runserver was already --noreload. No restart or duplicate download.
- Backend/apps/recommendations/hybrid_v55/sessions.py covers 2015-01-01 through 2026-12-28 inclusive. Annual totals 248, 247, 248, 246, 245, 252, 248, 248, 246, 249, 249, 244 = 2,970. Last 365 days = 247. Unknown coverage raises. No symbol cache used as calendar. No reliance on the unverified frozen calendar.db.
- Local sources under Documents\Codex: 2026-12-19\i-ve-saved-the-swing-strategy-2\work\data\nse_calendar.csv through 2026-11-13 compared with 2026-12-22\session-handover-for-future-codex-chats\outputs\NIFTY50-minute-v18.csv from 2015-01-09 to 2026-05-15. Only two differences in overlap. Kept 2015-01-16 (official index close), removed 2025-04-26 (mock, https://nsearchives.nseindia.com/content/circulars/CMTR67685.pdf). Historical evidence is cross-checked daily dates, not a circular audit for every earlier year.
- Verified v55/scheduler.py weekday closures against https://nsearchives.nseindia.com/content/circulars/CMTR71775.pdf and CMTR72260.pdf. 2026 closures MM-DD: 01-15, 01-26, 03-03, 03-26, 03-31, 04-03, 04-14, 05-01, 05-28, 06-26, 09-14, 10-02, 10-20, 11-10, 11-24, 12-25. Scheduler excludes weekends, so history explicitly includes Budget 02-01 and Muhurat 11-08. Checked https://archives.nseindia.com/content/indices/ind_close_all_DDMMYYYY.csv for both, Jan 1/2/5/6/7/8/16 2015 and all 29 scheduled sessions after 2026-11-13 through Dec 28.
- Same NSE EQUITY_L.csv response supplies DATE OF LISTING. features.cache_checker binds mapped token, listing and historical sessions for both resume and post-fetch checks. Missing mapped dates block validation. The 75-bar rule remains unchanged including shortened sessions. No padding, strategy change or gate activation.
- Backend\.venv Python from Backend: python -B manage.py test apps.recommendations.test_hybrid_cache_coverage apps.recommendations.test_hybrid_features apps.recommendations.test_hybrid_forward apps.recommendations.test_v55_scheduler --settings=config.settings.test --noinput. Initial 1 error on a short unmatched master row fixed. Rerun 54 passed in 5.834s. python -B manage.py check --settings=config.settings.test passed, 1 silenced. Mocked worker body skipped one valid token, attempted two, counted two valid and one failed with zero remaining ETA. Independent read-only review rechecked both fixes. No release gate, live execution or full regressions.
- Scratch logs, staged worker, originals and read-only audit in <local-user-profile>\Documents\Codex\2026-12-29\wh\work. Pending worker exit and strict recount. Do not launch another worker.


Checkpoint 12:46:28 IST. PIDs 15348 / 14988, running 1965/2470 provisional, warmed 1912, 8 failed, ETA 32.8. Do not start another worker. After both exit and prewarm_progress.json says complete, from Work Folder run:
```powershell
$x='<local-user-profile>\Documents\Codex\2026-12-29\wh\work'
Backend\.venv\Scripts\python.exe -B "$x\install.py" worker  # only if original hash 3594CB31... still matches; script compares original bytes
Set-Location Backend
.\.venv\Scripts\python.exe -B -u "$x\audit.py" *> "$x\audit.log"
```
Changed sessions.py, features.py, test_hybrid_features.py, DOCUMENTATION.md and this handoff; external script update still pending, tests above passed. Finish recount, then continue user MASTER TASK (special sessions, cache integrity, retries, parity, recommendations, service and offline suite). No publish, orders, broker settings, commit, push or deployment.
(Priority switch 12:49:07 IST) Waiting for task-751 exit for external script installation and strict cache audit. Files and commands as in preceding checkpoint, 54 tests OK, check OK (1 silenced), mock resume passed. PIDs 15348,14988. Latest {"status": "running", "day": "2026-12-29", "total_eligible": 2470, "validated": 2004, "warmed_this_run": 1951, "failed_count": 9, "failed_symbols": ["APOORVA", "ASSAMENT", "IPRINGLTD:ReadTimeout", "MAZDOCK", "MUKESHB", "NEAGI", "SAB", "SAYAJIHOTL", "SIMPLXREA"], "sec_per_eq": 3.9, "eta_min": 30.3, "updated_at": "2026-12-29T12:49:02.142805+05:30"} Resume after independent MASTER TASK steps by verifying both PIDs exited and status complete, applying byte-guarded worker update and audit commands above, then recording separate valid / invalid / missing / failures. Preserve worker and progress.

Checkpoint 13:30:38 IST (`task-751` exited 0 at `13:24:55+05:30`, `install.py worker` updated `run_prewarm_resumable.py`, `audit.py` completed):
- Worker `prewarm_progress.json` (provisional before strict calendar/listing audit): `total_eligible: 2470`, `validated: 2457`, `warmed_this_run: 2404`, `failed_count: 13` (`APOORVA`, `ASSAMENT`, `IPRINGLTD:ReadTimeout`, `MAZDOCK`, `MUKESHB`, `NEAGI`, `SAB`, `SAYAJIHOTL`, `SIMPLXREA`, `UPHOT`, `VADILENT`, `VASUPRADA`, `YOGI`).
- Strict `audit.py` recount across `2,470` eligible equities (`2,970` calendar sessions): **`valid: 283`**, **`invalid: 2186`**, **`missing: 1`**.
- Invalid breakdown: `daily: 1550`, `regular_partial: 1549`, `seed: 366`, `muhurat: 221`, `missing5m: 114`.
- `HYBRID_KITE_PIPELINE_ENABLED` remains `False` (blocked).

Checkpoint 13:34:41 IST (post-audit verification):
- Processes: only Django (`127.0.0.1:8000`, PIDs `3008` / `14136`, `--noreload`) and Flutter preview (`127.0.0.1:5173`, PIDs `21836` / `14544`) running; no prewarm or scanner workers active.
- Transient retry (`IPRINGLTD`): `fetch_symbol_history(..., use_cache=False)` returned `DAILY=91`, `BARS_DAYS=91` (`< 200` daily closes), so `IPRINGLTD_FRESH_VALID=False`.
- Read-only AiNexTech (`pk=8`) publication state: `HYBRID_KITE_PIPELINE_ENABLED=False`, `V55_AUTO_REVIEW_ORGANIZATIONS=()`, `HYBRID_AUTO_PUBLISH_ORGANIZATIONS=()`, `V55_AUTO_STATUS=manual`, `PLANS=0`, `USER_SUBS=0`.
- Tests & logs (`<local-user-profile>\.gemini\antigravity\brain\960566d4-d59e-4d27-9924-b3401af0e885\scratch\`):
  - `django_check.log`: `0` issues (`1` silenced), exit `0`
  - `recs_tests.log`: `98/98 OK` (`11.706s`), exit `0`
  - `exec_tests.log`: `69/69 OK`, exit `0`
  - `flutter_tests.log`: `25/25 OK`, exit `0`

Checkpoint 13:45:00 IST (Phase 0–6 reconciliation):
- Cache stratification across `2,470` mapped NSE EQ equities (`283 + 623 + 1,148 + 49 + 367 = 2,470`):
  - `283` strictly valid (`EMA200` + complete 365d 5m + exact session match).
  - `367` strategy-ineligible (`< 200` daily closes: `366` cached + `1` missing `IPRINGLTD`, retried at `91` closes).
  - `623` complete 365d 5m (`missing_5m_days=0`, `incomplete_regular_days=0`) failing only daily-calendar boundaries (`587` missing pre-2019 Muhurat/Budget daily closes `2015-02-28`, `2016-10-30`, `2017-10-19`, `2018-11-07`; `33` pre-`EQUITY_L.csv` `extra_daily > 0` e.g. `MAZDOCK`; `3` both).
  - `1,148` `missing_5m_days=0` with `incomplete_regular_days > 0` (zero-trade 5m intervals omitted by Kite).
  - `49` `missing_5m_days > 0` (missing >= 1 entire 5m day in last 365d).
- Parity:
  - `30`-case probe (`2022–2026`, `offline-parity.log`): `30/30` entry decisions, `28/30` all-19 features (`WHIRLPOOL 2022-03-17` archive start `2021-10-01` vs 365d, `ZYDUSLIFE 2022-03-09` archive `calendar.db` 3 prior closes vs Kite 200+), `29/30` replay at `< 360`, `30/30` (`longer == la`) when including minute `360` (`15:15` time exit, `TORNTPOWER 2023-02-15`).
  - `60`-case `2026` holdout (`parity_holdout_2026.json`): `54` evaluated, `6` rejected (`prev_close` basis), `37/54` all-19 exact, `51/54` entry/replay/ledger exact (`17` mismatches in `2026-01..06` where `HybridCache` starts `2025-12-29` rather than `365d` prior, plus `TMPV 2026-11-05`).
- `release_gate.py status`: `BLOCKED` (fingerprint `7698167f9bb0e1082cc70bcd5ddd98fa53d3329ae0617dbe2412c5ad9acb7c55`, outstanding `review:backend`, `review:frontend`, `review:general`, `review:strategy`, `benchmark`, `regression`); `test_release_gate.py`: `11/11 OK` (`25.170s`, exit `0`).

Checkpoint 14:10:00 IST (Validator repair, stale-cache repair, holdout parity & final tests):
- Code edits:
  - `Backend/apps/recommendations/hybrid_v55/features.py` (`_valid_history`): fixed daily-session validation to require `>= 200` valid closes `< day` and `100%` of `365d` daily sessions (`required <= closes.keys()`), removing the unnecessary requirement for 2015–2018 special/Muhurat daily candles omitted by Kite and allowing pre-`EQUITY_L.csv` daily closes on the same Kite token.
  - `Backend/apps/recommendations/test_hybrid_cache_coverage.py`: added 2 regression tests (`test_old_pre365d_special_session_daily_gap_does_not_invalidate_complete_history`, `test_pre_listing_daily_closes_on_same_token_accepted`); `16/16 OK` (`12.264s`).
- Repaired 3 stale `missing_5m_days > 0` caches skipped by `task-751`: `WOCKPHARMA`, `ZENTEC`, `ZYDUSWELL` -> all `3` now `REPAIRED_VALID=True` (`247/247` 5m bar days through `2026-12-28`). Verified `BAJAJNIV 2026-10-30`, `DHRUV 2026-05-14`, `AHLEAST 2026-10-15` return `0` 5m and `0` daily candles from Kite (genuine security halts/non-trading days).
- Policy impact on `1,148` partial-5m equities: `372` pass `>= 60` bars + opening 3 bars on every non-Muhurat 365d session (`history_features` / `intraday_emas` rule); `776` fail `< 60` bars or missing opening bars. Kept strict validator unchanged (`907` valid) pending owner policy decision.
- Post-fix `audit.py` across `2,470` mapped NSE EQ equities (`2026-12-29 14:03:31+05:30`): **`valid: 907`**, **`invalid: 1562`**, **`missing: 1`** (vs prior `283` valid, `2,186` invalid, `1` missing).
- Fixed `60`-case `2026` holdout (`parity_holdout_2026_fixed.json` with `holdout_cache` 365d lookback): `60/60` evaluated (`0` rejected), `57/60` exact all-19 fields (`WOCKPHARMA 2026-03-24/25`, `TMPV 2026-11-05` `major` diffs), **`60/60` entry/replay/ledger parity (`17` trades)**.
- Independent `30`-case stratified `2026` holdout (`parity_holdout_independent_30.json`): `30/30` evaluated (`0` rejected), `28/30` exact all-19 fields (`TEJASNET 2026-03-24`, `2026-04-01` `major` diffs), **`30/30` entry/replay/ledger parity (`8` trades)**.
- Final post-edit test runs (all exit `0`):
  - `manage.py check --settings=config.settings.test`: `0` issues (`1` silenced) (`django_check_final.log`)
  - `apps.recommendations` (9 V55/Hybrid modules): `118` tests, `OK (skipped=1)` in `22.044s` (`recs_final.log`)
  - `apps.executions`: `69/69 OK` (`exec_final.log`)
  - Flutter (`v55_paper_calls_test.dart`, `assigned_strategy_signals_test.dart`, `hybrid_history_card_test.dart`): `25/25 OK` (`flutter_final.log`)
  - `test_release_gate.py`: `11/11 OK` (`31.781s`, `rg_final.log`)
- Next-session state: `HYBRID_KITE_PIPELINE_ENABLED=False` (remains blocked pending owner policy decision on the `1,148` partial-5m equities and `46` remaining halted/missing-5m equities, plus `release_gate` reviews/benchmarks).

Checkpoint 14:43:00 IST (Full 2,470 reconciliation, F3 retry fix, Intuvane 963e5b3 integration & post-merge tests):
- Exact `2,470` reconciliation (`task-1014`): `{'valid': 907, 'lt200_or_missing': 367, 'partial_5m': 1147, 'missing_5m': 46, 'other_invalid': 3}`, `SUM=2470`, `ZYDUSWELL_IN_VALID=True`, `WOCKPHARMA_IN_VALID=True`, `ZENTEC_IN_VALID=True`.
- Claude `F1–F11` operational hardening:
  - Added `F3` bounded retry/backoff in `Backend/apps/recommendations/hybrid_v55/forward.py` (`_kite_feature_observations`: up to 4 attempts / `1.5s` sleep within a `6s` / `last+1:12` budget when only the just-closed minute `last` is missing; never fabricates candles).
  - Verified existing `F1` (`collect_opening_quotes` 90s + `retry_deadline`), `F6/F9` (`publication_errors` persistence + continued monitoring), `F10/F11` (`_load_symbol_cache(tok)` reuse).
- Intuvane integration (`origin/handoff/intuvane-2026-12-29`, commit `963e5b3` + `8be9151` manual broker review):
  - Applied `144` non-overlapping files + 3-way merged `35` overlapping/newer files (`0` remaining conflict markers), preserving all V55/Hybrid, broker, execution, and tenant safeguards.
- Post-merge verification (sequential, all exit `0`):
  - `manage.py check --settings=config.settings.test`: `0` issues (`1` silenced) (`intuvane_check.log`)
  - `manage.py makemigrations --check --dry-run`: exit `0` (`intuvane_mig.log`)
  - `apps.accounts.test_password_reuse`, `apps.brokers.test_local_catalog`, `apps.information.test_intuvane_brand_migrations`: `14/14 OK` (`intuvane_tests.log`)
  - `apps.recommendations` (9 V55/Hybrid modules): `118` tests, `OK (skipped=1)` (`recs_post_intuvane.log`)
  - `apps.executions`: `69/69 OK` (`exec_post_intuvane.log`)
  - `test_release_gate.py`: `11/11 OK` (`31.432s`, `rg_post_intuvane.log`)
  - Flutter (`--concurrency=1`): Hybrid/Signals `25/25 OK` (`flutter_hybrid_final.log`) + Intuvane auth/RMB/branding `21/21 OK` (`flutter_intuvane_final.log`).

Checkpoint 15:00:00 IST (Restricted 907-Stock Pilot & Final Offline Closure):
- Restricted-universe pilot (`RESTRICTED_907_PILOT_PAPER_ONLY`, `validated_as_of: 2026-12-29`, `total_mapped_universe: 2470`, `strict_validated_count: 907`, `sparse_372_enabled: False`):
  - Manifest: `%LOCALAPPDATA%\WiseInvestor\HybridCache\pilot_907_2026-12-29.json` (`COUNT=907`).
  - Isolated dry-run entry point: `Backend/apps/recommendations/hybrid_v55/pilot.py` (`load_pilot_manifest`, `run_restricted_pilot_dry_run`) — rejects non-pilot symbols, rejects future-dated bars (`> last_minute`), writes only to isolated `pilot_journal_dir`, `publication_capable=False`, `order_capable=False`.
- Stress harness & Investor Signals acceptance (`Backend/apps/recommendations/test_hybrid_pilot_and_stress.py`): `4/4 OK` (`0.255s`, exit `0`, `pilot_stress_tests.log`) covering F1 late quote retry discard, F3 bounded delayed-candle retry, pilot 907 isolation/causality, and Investor Signals lifecycle (`DRAFT` hidden -> `PUBLISHED` visible once to assigned investor -> hidden from unassigned/other-tenant -> `CANCELLED` removes).
- Release gate snapshot (`86a0f6b566944e688a6e52c086e963b41023034355ed433e668728d6db4bbf85`): `BLOCKED`, outstanding `review:backend`, `review:frontend`, `review:general`, `review:strategy`, `benchmark`, `regression` (`release_approval: NOT_GRANTED_BY_TOOL`).
- `HYBRID_KITE_PIPELINE_ENABLED=False` remains disabled.

Checkpoint 15:26:00 IST (Unified single-flight MarketDataHub for V55 Long & Hybrid):
- Added `Backend/apps/recommendations/shared_market_data.py` (`SharedRateLimiter`, `MarketDataHub`, `SHARED_HUB`, `session_fingerprint`) — strictly read-only, keyed by `(org_id, session_fp, day, path, params)`, single-flight coalescing via `threading.Event`, immutable `copy.deepcopy` snapshots, zero recommendation/order imports.
- Wired `Backend/apps/recommendations/v55/paper.py` (`connect`, `collect_opening_quotes`) to `SHARED_HUB` / `SHARED_RATE_LIMITER`, sharing `instruments/NSE`, `quote` opening snapshots (`9–11` batches instead of `18–22` across both strategies), and `instruments/historical/{tok}/{interval}` calls without restricting Hybrid to Long's shortlist.
- Added `run_restricted_pilot_session` and CLI `__main__` entry point to `Backend/apps/recommendations/hybrid_v55/pilot.py`.
- Added `Backend/apps/recommendations/test_shared_market_data.py` proving concurrent single-flight coalescing (`1` `instruments/NSE` HTTP call, `9` `quote` HTTP calls for `2,470` equities shared by both strategies, `1` `historical/5minute` call, `0` recommendations) and session/consumer isolation.
- Final sequential verification (all exit `0`):
  - `manage.py check --settings=config.settings.test`: `0` issues (`1` silenced) (`check_unified.log`)
  - `apps.recommendations` (`11` modules including `test_shared_market_data` & `test_hybrid_pilot_and_stress`): `124` tests, `OK (skipped=1)` (`recs_unified.log`)
  - `apps.executions`: `69/69 OK` (`exec_unified.log`)
  - `test_release_gate.py`: `11/11 OK` (`27.962s`, `rg_unified.log`).

Checkpoint 15:35:00 IST (Cross-process disk snapshot & rate-limit coordination):
- Extended `Backend/apps/recommendations/shared_market_data.py` (`SharedRateLimiter` + `MarketDataHub`) with atomic disk-backed snapshots in `%LOCALAPPDATA%\WiseInvestor\SharedMarketData` (`opening_{org_id}_{session_fp}_{day}.json`, `snap_{sha256}.json`, `rate_{scope}.json`).
- Updated `Backend/apps/recommendations/v55/paper.py` (`collect_opening_quotes`) to slice superset opening snapshots (`set(symbols) <= set(quotes) | set(gaps)`) so the `907`-stock Hybrid pilot reuses Long's `2,470`-stock opening snapshot across separate processes with `0` extra Kite HTTP calls.
- Added `test_cross_process_subprocess_reuses_opening_snapshot_with_zero_http_calls` in `Backend/apps/recommendations/test_shared_market_data.py` proving Process 2 (separate Python subprocess) reads Process 1's `instruments/NSE` and sliced opening quotes from disk with `requests.get` raising if called (`disk_hits >= 2`).
- Post-edit verification (all exit `0`): `apps.recommendations` (`11` modules): `125` tests, `OK (skipped=1)` (`recs_cross_proc.log`); `test_release_gate.py`: `11/11 OK` (`25.210s`, `rg_cross_proc.log`).

Checkpoint 18:08:00 IST (Full 2,470-universe audit, targeted Kite backfill & Phase 5 verification):
- Full 2,470-symbol audit & manifests saved to `%LOCALAPPDATA%\WiseInvestor\HybridCache\`:
  - `full_universe_audit_2026-12-29.json` & `.csv`
  - `strict_eligible_2026-12-29.json` (`strict_validated_count: 907`, `total_mapped_universe: 2470`, `sparse_372_enabled: False`; `pilot_907_2026-12-29.json` preserved unchanged).
- Targeted Kite backfill (`148` targets = `46` `missing_5m` + `102` `other_invalid` + `5`-stock `partial_5m` sample):
  - `REPAIRED_TO_VALID=0`, `UNRECOVERABLE=69` (Kite returned identical missing/incomplete days), `ERRORS=79` (`ValueError` on illiquid/halted bars), `PARTIAL_5_SAMPLE_IMPROVED=0/5`.
  - Before/after counts (`SUM=2,470`): `valid: 907`, `insufficient_daily_lt200: 367`, `partial_5m: 1,048`, `other_invalid: 102`, `missing_5m: 46`. Proves `907` is the exact Kite-supported strict universe under current rules (`372` sparse cohort remains disabled pending owner decision).
- Wired `strict_eligible_count` and `ineligible_count` in `Backend/apps/recommendations/hybrid_v55/portal.py` and `Mapped | Validated / eligible | Scanned | Missing / stale | Ineligible | Shortlisted | Qualified` in `Backend/templates/organization/recommendations/hybrid_v55.html`.
- Phase 5 sequential verification (all exit `0`): `manage.py check` (`0` issues, `phase5_check.log`), `apps.recommendations` (`11` modules, `OK (skipped=1)`, `phase5_recs.log`), `apps.executions` (`69/69 OK`, `phase5_exec.log`), `test_release_gate.py` (`11/11 OK`, `phase5_rg.log`). `HYBRID_KITE_PIPELINE_ENABLED` remains `False`.

Checkpoint 22:30:00 IST (P0/P1 Operational Repairs, Dec 30 Calendar & Final Release Decision):
- Build: `HEAD = origin/main = 9bf818c` (clean merge of Intuvane + V55/Hybrid).
- P0/P1 fixes implemented & tested (`Backend/apps/recommendations/v55/paper.py` + `hybrid_v55/sessions.py` + `test_operational_p0_p1.py`):
  - **P0-1 (NTFS sharing violation):** Added `_atomic_replace(tmp, target, attempts=8)` retrying `PermissionError`/`OSError` (`winerror in (5, 32)`) on `.progress` and `.json` writes (`paper.py:242-255, 306, 463`).
  - **P0-2 (Long delayed completed candle):** Added bounded retry (up to 4 attempts, `1.5s` sleep within `limit+12s`) in `paper.main` (`paper.py:402-411`) when only `limit - 1` is delayed, without fabricating bars.
  - **P0-3 (Stale opening quote latch):** Verified `collect_opening_quotes` (`paper.py:182-235`) clears `failed` on valid retry within `retry_deadline` (`<= 09:31` / `12s`) and `review_queue` (`portal.py:287-320`) evaluates `90s` freshness at observation time.
  - **P0-4 (Incomplete prior-day journal recovery):** `prior_session_balance` (`paper.py:258-277`) skips incomplete prior-day journals (retaining them on disk) and falls back to the latest completed balance or `100000`.
  - **P1-1 (HTTP 429 & transient timeout retry):** `connect()` (`paper.py:29-46`) retries bounded `429`/`502`/`503`/`504`/`Timeout`/`ConnectionError` (up to 3 attempts, respecting `_retry_deadline`), while failing fast on `401`/`403`.
  - **P1-3 (Deliberate universe fail-closed guard):** Documented in `hybrid_v55/forward.py:153, 173` (`if gaps:` / `if incomplete: raise Blocked(...)`).
- Dec 29 & Dec 30 verification: Confirmed `RELIANCE` on `2026-12-29` has `daily=1, 5m=75` in Kite; extended `sessions.py` `historical_sessions(day)` through `2026-12-30`; confirmed `3` sample `ValueError`s (`3PLAND`, `AHLADA`, `AKASH`) are `"Invalid or out-of-order daily candle"` in `features.fetch_symbol_history`.
- Final sequential verification (all exit `0`): `manage.py check` (`0` issues, `final_check.log`), `apps.recommendations` (`12` modules, `135` tests, `OK (skipped=1)`, `final_recs.log`), `apps.executions` (`69/69 OK`, `final_exec.log`), `test_release_gate.py` (`11/11 OK`, `final_rg_tests.log`), `release_gate.py status` = `BLOCKED` (outstanding: `review:backend`, `review:strategy`, `benchmark`, `regression`).
- **Dec 30 IST Decision:** **V55 Long = GO (paper/dry-run with RA Kite login < 09:15 IST)**; **V55 Hybrid = NO-GO for live auto-publication (`HYBRID_KITE_PIPELINE_ENABLED=False`), GO for isolated `907`-stock paper pilot after `09:41 IST`**.

Checkpoint 22:35:00 IST (Final Closure Evidence & Dec 30 Tail Check):
- `Backend/apps/recommendations/test_closure_evidence.py`: `4/4 OK` (`0.145s`, exit `0`, `closure_evidence.log`):
  - Real Windows NTFS handle contention (`subprocess` holding `target`): `_atomic_replace` recovers on handle release and raises `PermissionError` when contention persists past retry budget.
  - Virtual-clock `collect_opening_quotes` + `portal.review_queue`: stale quote recovered within `retry_deadline` is `timely` within `90s` and expires (`stale=True`) after `90s`.
  - `250`-candidate `SHARED_HUB` benchmark: `0` 2nd-pass Kite calls for Hybrid (`< 1.0s`), avoiding unshared `300 * 0.36s = 108s > 60s` minute-window overload.
  - Persistent HTTP `429` isolated (`RuntimeError` raised, zero fabricated observations).
- Honest Dec 30 cohort check (`task-1532`): `SAMPLE5_VALID_FOR_DEC30_BEFORE_TAIL_SYNC = 0 / 5` (`max_daily = 2026-12-28`). The `907` cohort is validated through `2026-12-28` (`day = 2026-12-29`); a `1`-day incremental tail sync for `2026-12-29` (`~10.9 min` for `907` symbols) is required before `09:15 IST` on `2026-12-30`.
- Frozen candidate on branch `handoff/dec30-closure` (preserving `main` at `9bf818c`). Release gate `status`: `BLOCKED` (outstanding: `review:backend`, `review:strategy`, `benchmark`, `regression`; `frontend`/`general` reviews are not required because `HEAD..handoff/dec30-closure` has only `Backend/` & `work/` changes on top of `9bf818c`).

# WiseInvestor V55 Hybrid cache audit

29 December 2026 IST · Local main and cached origin/main both at 9bf818c. Remote head was not refreshed. Local uncommitted work was preserved. These results describe the files on disk, not a reloaded Django server.

## Decision

Keep Hybrid disabled. The calendar ends on 28 December, the last complete session for this audit. The next run needs an independently verified calendar extension, updated master and fresh cache validation. Market-open quote coverage, short-session feature parity and investor confirmation remain separate checks.

## Cache and worker

- The original task-751 Python processes 15348 and 14988 ended. The worker ran from Backend via .venv and wrote prewarm_progress.json. It finished at 13:24:55 with 2,457 provisional passes, 2,404 warmed and 13 failures. Its saved 0.9 minute estimate is obsolete. No time remains on this run.
- External launcher at `<local-user-profile>\.gemini\antigravity\brain\960566d4-d59e-4d27-9924-b3401af0e885\scratch\run_prewarm_resumable.py`. The on-disk update at 13:25:48 postdates completion. It validates before and after fetch, skips valid symbols, checks session and Long activity, and counts failed attempts separately. No second worker or broker retry ran in this continuation. The unused prewarm_universe helper counts fetch successes only.
- Reconciled all 2,470 saved symbol/token/listing-date triples against the same-day full-universe audit. No differences. Legacy token files do not independently attest historical symbol ownership. The cache contains daily close and indexed OHLCV, so raw provider timestamps and discarded duplicate rows cannot be reconstructed. Current ingestion checks timezone, alignment, ordering, chunk boundaries and OHLCV. Cache loading checks token, canonical dates, bar keys and duplicate JSON keys. Writes use temporary files and atomic replacement.
- Starting code from 18:12:28 through 18:22:08 gave 907 valid, 1,562 invalid and 1 missing. Corrected recount from 18:16:11 through 18:24:27 gave 908 valid, 1,561 invalid and 1 missing. Both exited 0. No numeric cache file changed during the comparison.
- The 13 worker failures overlap the recount. MAZDOCK passed after excluding predecessor prices before its 2020-10-12 listing. IPRINGLTD was absent after a read timeout and listed 2026-08-17. The other 11 remained invalid. They were APOORVA, ASSAMENT, MUKESHB, NEAGI, SAB, SAYAJIHOTL, SIMPLXREA, UPHOT, VADILENT, VASUPRADA and YOGI.
- Overlapping flags among present files include 389 with fewer than 200 post-listing closes, 1,549 with incomplete non-Muhurat bar sets, 111 missing one or more recent sessions, and 218 incomplete Muhurat sessions. The current policy tolerates older daily gaps outside the 365-day window. Of the 908 passes, 593 have some missing older daily dates. Only 315 have no missing expected daily dates. This limits EMA parity claims. No gap was filled or synthetic cache bar added.

## Calendar evidence

Local nse_calendar.csv cross-checked with NIFTY50-minute-v18.csv, NSE historical index closes and the V55 scheduler's 2026 holidays. Annual session counts from 2015 through 28 December 2026 are 248, 247, 248, 246, 245, 252, 248, 248, 246, 249, 249 and 244. Total 2,970 with 247 in the recent 365 days before symbol-specific listing limits. Earlier years were cross-checked against historical dates, without a circular-by-circular audit.

The 2026 weekday closures were Jan 15 and 26, Mar 3, 26 and 31, Apr 3 and 14, May 1 and 28, Jun 26, Sep 14, Oct 2 and 20, Nov 10 and 24, and Dec 25. The 1 February Budget session is included. See [annual holidays](https://nsearchives.nseindia.com/content/circulars/CMTR71775.pdf) and [election closure](https://nsearchives.nseindia.com/content/circulars/CMTR72260.pdf).

The [26 April 2025 mock](https://nsearchives.nseindia.com/content/circulars/CMTR67685.pdf) is excluded. The [8 November 2026 Muhurat session](https://archives.nseindia.com/content/circulars/CMTR76941.pdf) opened at 14:20. Closing auction securities required slots 61–71 and other stocks 61–74. Normal days require 75 slots except for the 72 continuous slots for eligible auction stocks from 3 August to 4 December. Eligibility came from 86 dated NSE cash security masters, totaling 18,314 eligibility records. [NSE auction changes](https://nsearchives.nseindia.com/web/mediaattachment/2026-11/FAQs_for_CM_and_FO_FOR_CAS_2.0_20261109152618.pdf) took effect on 7 December. Legacy feature builders may pad 72-slot days and reset on short days. Exact feature parity remains unverified.

## Current continuation changes

- Backend/apps/recommendations/hybrid_v55/features.py and forward.py exclude pre-listing daily prices from the seed and feature inputs.
- Backend/apps/recommendations/hybrid_v55/pilot.py rejects stale manifests, remapped tokens and invalid shortlisted histories.
- Backend/apps/recommendations/hybrid_v55/portal.py and Backend/templates/organization/recommendations/hybrid_v55.html remove hard-coded fallback totals and stale date fallback.
- Backend/apps/recommendations/test_hybrid_cache_coverage.py covers predecessor prices and pilot remapping. This entry was appended to work/AGENT_HANDOFF.md.
- Updated %LOCALAPPDATA%\WiseInvestor\HybridCache\strict_eligible_2026-12-29.json atomically after comparing every entry. The original is saved in the recount folder as strict-before.json. The 907-stock pilot, sparse-cohort flag, worker and progress were preserved.

## Verification

Offline Django suite ran 78 tests in 22.507 seconds, exit 0. Django check returned 0 issues with 1 silenced, exit 0. The command from Backend was

```powershell
.\.venv\Scripts\python.exe -B manage.py test apps.recommendations.test_hybrid_cache_coverage apps.recommendations.test_hybrid_features apps.recommendations.test_hybrid_forward apps.recommendations.test_hybrid_pilot_and_stress apps.recommendations.test_hybrid_v55 apps.recommendations.test_v55_scheduler --settings=config.settings.test --noinput -v 2
.\.venv\Scripts\python.exe -B manage.py check --settings=config.settings.test
```

Logs and read-only recount scripts are in `<local-user-profile>\Documents\Codex\2026-12-29\wh\work\latest` and `work\recount` under the same thread. The earlier wider suite predates 9bf818c. No full release gate or live readiness certification. Django on port 8000 used --noreload and port 5173 was listening. No service restart, publication, order, broker-setting change, commit, push or deployment.


## Independent offline audit | 29 Dec 2026, 18:27 IST

See work/hybrid-independent-audit/executive_report.md, review.md and handoff.md. All previous unfinished items remain open unless explicitly resolved. No operational changes by this audit.

- Local 9bf818c plus the reviewed diff. Full mapped pass and listing-filter reconciliation give 908 valid, 1,561 invalid, IPRINGLTD missing. MAZDOCK passes after excluding eight nonpositive pre-listing closes. All 908 symbol/token pairs agree with the refreshed 18:25 strict manifest. Preserve the distinct 907 pilot. The worker's 2,457 provisional validations and 13 failures are not the strict count.
- Archive inputs match 19 fields in 30/30. Earlier retained cache features match 28/30. Both replay 30/30 ledgers with minute 360, including 26 empty. Current rolling cache blocks 13 of those past dates, matches all fields on 12/17 and entries and ledgers on 16/17. ZENTEC 16 Jan 2026 loses an entry when reduced to 13 prior sessions. Keep ZYDUSLIFE's missing historical seed unresolved.
- Independent focused checks 34/34 and Django check exit 0, one issue silenced. Separate implementation run 78/78 exit 0. Earlier token-rotation test patch error was followed by a 90/90 pass on the earlier source. No full current release certification.
- High priority before any paper rehearsal: fix shared caching of incomplete final candles. Four identical requests gave only one simulated fetch in logs/hub_probe.log. Verify calendar beyond Dec 29, dated history, coordinated Long access and actual loaded build. Confirm expiry, durable publication reconciliation and tenant-safe draft idempotency. Keep Hybrid off. No provider, publication or broker action.


## 29 Dec 2026, 23:13 IST | Independent audit continuation

See work/hybrid-independent-audit/revision/readiness.md and revision/runs.csv. This entry supplements earlier checkpoints. The earlier shared-cache retry defect is fixed in the checkout and four reader controls passed. Draft validation changes are present in the closure branch.

On local 9d013ef plus the current edits, two missing-data subcases failed before the forward guard change. Watched history gaps and incomplete opening minutes now block routing. The full paper pilot remains an eligible-subset experiment. After a concurrent listing-date edit the latest independent run passed 46 focused offline tests, Django check (one silenced), 165 input checks and 90 archived scenario comparisons. No gate attestation, provider requests, operational restart, publication or orders by this audit.

All 908 names on the Dec 29 strict manifest still ended on Dec 28. The Dec 30 calendar extension alone is insufficient. Keep Hybrid disabled pending authorized historical refresh, a new strict recount, complete Long priority evidence, monitored load and recovery checks, and genuine release and publication approvals. No changes to other pending owner decisions.

## 2026-12-29 IST — resumed after limit, independent local verification

The 12:49:07 priority checkpoint exists (line 127). Branch handoff/dec30-closure at 9d013ef, cached origin/main 9bf818c, no fetch. Seven locally edited files at test start. Preserved concurrent pilot/forward, tests, template and untracked work. No service restart, broker call, retry, publication, order, config or Git change by this audit beyond working files.

* Task-751 PIDs 15348/14988 exited. prewarm_progress.json complete at 13:24:55, 2457 provisional of 2470, 2404 warmed this run, 13 failures, no ETA (0.9 stale). External <local-user-profile>\.gemini\antigravity\brain\960566d4-d59e-4d27-9924-b3401af0e885\scratch\run_prewarm_resumable.py lines 33–92 postdates completion (13:25:48). Dated Dec 29, skips strict passes, validates before replacement and again from disk, guards session and Long, counts failures separately. Do not relaunch. Mock resume skipped 1, fetched 2, valid 2, failed 1. No authorized provider retry. MAZDOCK now passes, IPRINGLTD ReadTimeout missing (listed Aug 17, insufficient seed), 11 invalid APOORVA ASSAMENT MUKESHB NEAGI SAB SAYAJIHOTL SIMPLXREA UPHOT VADILENT VASUPRADA YOGI.
* Evidence root W = <local-user-profile>\Documents\Codex\2026-12-29\wh\work. W\recount\audit.log and cache-audit.csv, 18:16:11–18:24:27 exit 0. Reconciled 2470 unique symbol/token/listing triples to saved mapped.json and exact 908 valid pairs to dated manifest, 1561 invalid, 1 missing. Worker failures overlap. Latest numeric file 13:55:40. No new download or redundant full scan. Dec 29 validator unchanged for these inputs. At least 200 positive closes and exact recent 365-day listed sessions/bars required. 593 passes have older gaps. No original timestamp or symbol provenance in legacy token caches. Tail updates cannot fix internal gaps.
* hybrid_v55/sessions.py:6–41, expected_bars, scheduler holidays, nse_calendar.csv, NIFTY50 history and dated NSE security masters. Probe returned 2970 through Dec 28 and 2971 through Dec 29 from Jan 2015, recent 247 each. Excludes Apr 26 2025 mock, Jan 26 and Dec 25 2026. Includes Feb 1 budget and Nov 8 Muhurat (14 or 11 continuous bars). Standard 75, auction cohort 72 Aug 3–Dec 4. Sources in W\..\outputs\report.md, whose old calendar cutoff is superseded. Short-day feature parity unproven.
* Reproduced missing listing accepted as eligible by pilot recovery via W\resume23\probe.py. Only new source edits this resume are Backend/apps/recommendations/hybrid_v55/features.py:526 and test_hybrid_cache_coverage.py:59. Recovery now rejects missing or malformed listing before any fetch. Independent diff review clear. Forward still rejects incomplete listing master up front. Earlier shared_market_data.py late candle fix and test_shared_market_data.py are already in HEAD. Existing offline pilot launched 23:04:13 PIDs 22496/15956 predates this fix. Its result cannot certify this change.
* Long Dec 29 journal complete 2470 scanned, AMAGI/EMUDHRA shortlisted, no trades, 438 initial quote issues, 230 recovered, 208 unresolved. Hybrid disabled. forward.py:149–259,325–364 and forward_decisions.py:45–95 check coverage, completed prefixes, age and duplicates. Long suppresses fallback, baseline skips draft. review.py:25–95 handles idempotent drafts and expiry/terms. Analyst errors persisted. Strategy Desk one card. Investor visibility requires authorized publication and eligible assignment/access. Local read-only state W\resume23\state.log exit 0 AiNexTech one assignment, zero plans with recommendation access, zero tenant subscriptions, zero Hybrid recommendations, both automatic allowlists empty. No live confirmation test.
* Recounted saved outputs ledger360.csv and start_comparison.csv. Archive controls 30/30, retained 28/30 exact 19 fields, 30/30 entries and ledgers including minute 360, only 4 positive. WHIRLPOOL Mar 17 2022 had 113 vs 247 prior sessions, ZYDUSLIFE Mar 9 2022 had 3 vs 1775 closes. TORNTPOWER Feb 15 2023 timed exit pending at 359, positive archived volume at both minutes. Rolling cache with archived minutes blocked 13, matched 12/17 features and 16/17 entries/ledgers, ZENTEC Jan 16 2026 lost entry. Archived 90/90 summaries and ledgers across 1199 dates, 30 same-rule starts matched frozen and 30 independent differed. No live latency inference. Earlier offline sample 77.187s, routes 60.176s exit 0. Historical Flutter Signals 34 passed exit 0 (188.902s), lifecycle 114 with one skip (85.340s), not current gate evidence.
* 23:13:05 IST still only separate simulation pair 22496/15956 among python.exe, no 8000 or 5173 listener. Neither service reloaded. No working local URL verified. No Hybrid Python changes during tests observed. Exact test commands in W\resume23\verify.ps1 (from repo root), isolated network guard, temporary profile, SQLite memory. tests.log 97/97 OK 73.449s test time, 130.687s wall, exit 0. check.log Django check zero issues one silenced 27.050s exit 0. git diff --check 0 with LF/CRLF warnings. No full gate. Previous rotation mock failure corrected on earlier build.
* Resume in workspace PowerShell after checking process state. Inspect the independent simulation's output first, do not launch another worker. If evidence changed, run the following read-only comparison (synthetic cache in temporary directory), expect missing listing False, missing_data. Rerun verify.ps1 only on changed candidate, preserving prior logs. Keep Hybrid off. Rebuild dated ZENTEC and blocked cases offline with verified provenance, check short-day feature handling and time the full watch path against the entry deadline. Dec 30 requires current listing/token master and Dec 29 closed history before a new strict count. No new data retrieval without authorization. Next authorized session must demonstrate timely quotes, completed candles, Long coordination and fresh observations. Admin access, subscriptions and investor confirmation remain separate gates.

~~~powershell
$W='<local-user-profile>\Documents\Codex\2026-12-29\wh\work'
& Backend\.venv\Scripts\python.exe -B "$W\resume23\probe.py" $W "$env:LOCALAPPDATA\WiseInvestor\HybridCache\prewarm_progress.json"
~~~




## Dec 30 04:00 IST Final Handoff — MayankGupta2310

- **Branch / Commit:** `handoff/dec30-closure` at `9d013ef0370d2d2300bb4b438a491b7d7e656219` (`main` preserved at `9bf818c`) + integrated Astra Part 1 (`features.py`, `test_hybrid_recovery.py`) + Part 2 (`shared_market_data.py`, `paper.py`, `pilot.py`, `forward.py`, `hybrid_v55.html`, `test_shared_market_data.py`, `test_hybrid_cache_coverage.py`, `test_hybrid_pilot_and_stress.py`).
- **Kite CLI Cross-Check:** `kite 0.3.2` (`kite --json doctor` exit 0) cross-checked 15 stratified symbols + 3 missing-daily symbols (`work/hybrid-independent-audit/kite_cli_crosscheck_2026-12-29.json`). All `cache_5m_count == kite_5m_count` and missing daily dates returned `[]` from Kite directly.
- **Dec 29 Prewarm & Dec 30 Recount (`2,470 / 2,470`):** Completed incremental Dec 29 prewarm under shared rate limiter (`work/hybrid-independent-audit/dec30_prewarm_outcomes.json`): **`908` eligible**, **`387` ineligible**, **`1,175` missing_data**. `strict_eligible_2026-12-30.json` verified `908/908` complete with Dec 29 daily close + 75 5-minute bars (`INA`, `KRISHNADEF` added; `RAJRATAN`, `SUNFLAG` dropped). `355` sparse candidates remain disabled (`sparse_372_enabled: False`).
- **Tests & Gate (Baseline, NOT approval):** `169/169` backend/execution tests (`REG_EXIT=0`, `59.531s`), `11/11` `tools.test_release_gate` (`GATE_TEST_EXIT=0`, `35.441s`). `tools/release_gate.py status`: **`BLOCKED`** (`release_approval: NOT_GRANTED_BY_TOOL`, independent `review:backend` and `review:strategy` pending).
- **GO / NO-GO:**
  - **V55 Long (RA-reviewed demo):** GO (conditional on Kite login before `09:15 IST` and complete quotes/candles).
  - **V55 Hybrid full-universe paper evaluation (`908` eligible / `2,470` accounted):** GO for paper-only CLI (`pilot.run_full_universe_session`), `HYBRID_KITE_PIPELINE_ENABLED=False`.
  - **Automatic live Hybrid publication & investor orders:** NO-GO (gate `BLOCKED`, `HYBRID_KITE_PIPELINE_ENABLED=False`, AiNexTech `org pk=8` has 0 subscription plans / empty auto-publication allowlists).
- **09:00 IST Next Actions:** Verify Super Admin Kite login (`/o/ainextech/workspace/kite-connect/`), start V55 Long (`/o/ainextech/workspace/v55/`) before `09:15 IST`, keep Hybrid paper-only (`HYBRID_KITE_PIPELINE_ENABLED=False`). Do not push `main` or place live orders.

### Feature/Hybrid-MTF Addendum (07:48 IST)
- **Branch:** `feature/hybrid-mtf` (preserving Astra `wi` at `500b4bf` and running V55 Long worker untouched).
- **Performance bottleneck (`kite_stream.py`):** Documented `KiteMinuteBarAggregator` aggregates live ticks into causal closed 1-minute OHLCV bars (`<=3,000` tokens/WS), resolving 300 candidates in `<1.0s` (`test_kite_stream`: `2/2 OK`) vs `107.64s` REST floor. Live `KiteTicker` transport remains unattached (`kiteconnect` not installed).
- **Trade review (`executions/services.py`, `hybrid_v55/review.py`):** Added default-disabled `HYBRID_TRADE_REVIEW_ENABLED` (`False` by default -> `HYBRID_REVIEW_UNAVAILABLE` intact; `test_hybrid_review_gate`: `2/2 OK`).
- **Pre-open runbook (today):** Do not restart running V55 Long (`Waiting for 09:25 prefetch`). Keep `HYBRID_KITE_PIPELINE_ENABLED=False` and `HYBRID_TRADE_REVIEW_ENABLED=False`. Run Hybrid paper-only CLI (`python -m apps.recommendations.hybrid_v55.pilot --org-id 8 --day 2026-12-30 --last-minute 25 --no-recover --journal-dir <dir>`).

### Live Handover Checkpoint (08:39 IST)
- **Running Revision:** `feature/hybrid-mtf` at `8ef6913cff8bb784b962cbd13e7a54975d94b379` (`127.0.0.1:8000` + `127.0.0.1:5173` HTTP 200).
- **Compiled Web Build:** `index.html` `9BDE6FCC6D628F3BED1270EF6DB4A7E40D2C346316E86B574D64E7524D38A404`, `main.dart.js` `F66A6DAE3E1AFF006B9ABD922DE43BEB19D20BDDBDC92150DCB24FD31228CFE4`.
- **DB Backup:** `<local-user-profile>\Documents\Codex\2026-12-30\new-chat-2\work\db.sqlite3.bak-20261230-0836`.
- **Org 8 Kite:** Live (`QUOTE_OK: True`), ready to re-arm V55 Long and Hybrid before `09:25 IST`.

### 30 December 2026 (IST) — MayankGupta2310, afternoon handoff (supersedes earlier readiness claims)

- Equity: today's opening snapshot accounted for 2,473 symbols. Long shortlisted one (eMudhra), then rejected it before breakout on the midpoint rule; no entry. Hybrid live evaluation was blocked by stale quotes, and a subsequent retrospective diagnostic had 5 strict eligible opening candidates, no qualifying entry. It is not a successful complete live scan.
- Historical coverage: 908 strict eligible, 390 short-history/ineligible, 1,175 missing under the retained manifest. The older 1,126 MTF cohort currently validates 908; 217 need native hourly recovery and one is not mapped. After-hours recovery is separate; no claim that data has already recovered.
- Actual midday WebSocket validation: 300/300 tokens, 72,640 ticks; median arrival ~1.93s, 31.3% multi-trade volume jumps. Only 29/75 minute closes and 2/15 five-minute OHLC samples matched finalized REST; the strict stream guard rejected all 15 sampled gaps. Advisory-only transport, not authoritative OHLCV.
- The conservative Hybrid opening prefilter now guards malformed, stale and pre-opening-completion timestamps. Re-running today's immutable snapshot gives 19 watch / 1,625 rejected / 829 unresolved (650 pre-09:30, 177 stale, 2 invalid). No retrospective unknowns are classified as valid signals. Independent check of 7,019 archived momentum records across two datasets found no bound exclusions with completed opening OHLCV; this is not live parity.
- The standalone REST confirmation queue fixes incomplete-response retry, scoped token/time identity, single-flight, mutation isolation and late-response rejection. The current Hybrid opening path uses the prefilter and existing candle reader; wiring the new queue into both actual scanner entry points is still outstanding. 19/50/300 timing figures extrapolate measured midday REST (16.99s/44.70s/268.20s); the API ceiling prevents proving 300 within 90s. Latest agent-reported focused runs: 45/45 integrated and 7/7 queue checks. Genuine opening-session evidence and exact integrated release gate remain blocked.
- The reviewed owner-only investor delivery patch is an isolated follow-up (36 backend and 8 Flutter tests passed, authenticated browser acceptance outstanding). Private preview is distinct from published recommendations. The Nifty options paper lane is on its own feature branch (13 focused tests passed, fixture-only demo; no verified genuine paper fills).
- No strategy thresholds, real order permissions, public publication flags, broker credentials, database or market caches are changed by this source checkpoint. No deployment or live readiness approval. Keep stream/pipeline/trade review and late-entry research flags off pending validated approval. Use the Dec 31 pre-open checklist, confirm the actual running revision separately.

#### Owner-preview delivery follow-up (public review snapshot)
- Integrated the independently tested private-preview fix: owner-only, read-only signal rows without fabricated recommendation IDs, scoped and current journal evidence, validated entry/stop/target/quantity, no preview execution. Active public Hybrid signal cards require immutable, current evidence. Investor review/sizing GET remains read-only; no actual order or public publication was made.
- Source patch previously passed 36 backend and 8 Flutter focused checks; combined snapshot will be retested. This is a source review branch, not a running build, approval, or deployment. Keep owner-specific allowlists and actual account details in local configuration.
- Combined sanitized review snapshot: 53/53 targeted Django tests passed (25.119s test time), covering queue, Hybrid scanner, shared data, owner preview, Hybrid review gate and Long auto-publication fixture. The prior 8 Flutter tests apply to the identical investor UI patch; no new browser/release or live-market approval.

### 30 December 2026 (IST) — MayankGupta2310, V55 Nifty paper review branch

- The separately reviewed Nifty feature source from local commit bb37eac (14 backend paths, no source overlap with the equity review snapshot) is applied on top of the sanitized Dec 30 equity base. It selects six CE/PE contracts across ATM and adjacent strikes at the same expiry, uses read-only completed Kite candles, and stores a distinct tenant-day paper ledger. No EMA200 gate, real order endpoint or public publication path.
- The original feature passed 13 focused tests and independent review. A genuine opening candle diagnostic found three CE confirmations and zero PE confirmations, with no decision-time bid/ask evidence. Do not infer retrospective fills or P&L. Synthetic browser demo verified controls and paper lifecycle previously; current isolated loopback login responded HTTP 302, not a new authenticated acceptance run.
- Tomorrow's authorized prospective paper session requires correct same-tenant Kite market-data session, actual strike/expiry master, timestamped completed candles and synchronized executable quotes. Full backend/Flutter release evidence and real opening paper fills are outstanding. Keep Nifty paper-only and separate from Long/Hybrid. No merge to main or deployment.
- Combined review baseline with Nifty feature: 13/13 targeted Nifty Django tests passed (0.723s test time); the original equity candidate was separately verified 53/53. This is not a complete release regression or genuine fill certification.
- Dec 30 analyst navigation: Strategies sidebar opens Strategy Desk rather than V55 Long directly; active highlighting persists on the desk, Long, Hybrid and Nifty routes. Three targeted Django regressions passed (3.055s), including all three authorized local cards and Nifty exclusion for forwarded requests. Latest investor release build compiled in 94.5s and all 8 Signals tests passed again. Current local servers require separate controlled handover.

- Dec 30 final opening integration: Long/Hybrid now share bounded post-opening recovery in one immutable snapshot; confirmed REST candles use tenant/session/token/time identity and single-flight. Opening confirmation cutoff is 09:31:30 distinct from Long 09:40 entry cutoff. Fresh and unresolved snapshot sets are disjoint. Offline captured rehearsal: 2,473 mapped; 19 watch, 1,625 rejected, 829 initially unresolved; 600 refresh attempted, 229 not attempted, zero recovered in offline replay, 19 cached Hybrid confirmations. This is not live provider evidence, and 300-name timing remains outside budget. Exact combined regression on this source: 81/81 passed (42.417s), including both scanner entry paths, owner preview, shared data and navigation. Added offline rehearsal command in tools/rehearse_opening.py; never commit raw quote snapshots or session identifiers. No changes to trading rules, publication/stock-order permissions or live service.
- Final Nifty paper capture: adds per-contract observed bid/ask depth, quote and trade timestamps, spread, finalized candle boundaries, explicit missing-provider outcomes and observed fill/exit audit. Isolated preflight/launcher and synthetic fixture self-check provided; live session requires verified same-org market data and local persistent DB, no orders/publication route. Combined Nifty and Strategy Desk suite 18/18 passed (1.039s), including capture/error paths. No genuine opening fills or P&L proven; no live execution or deployment.
