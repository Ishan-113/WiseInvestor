# WiseInvestor Hybrid handover for a new Codex session

Updated 2026-12-29 12:25 IST. Workspace: `C:\Users\gsang\OneDrive\Desktop\Work Folder`.

## User's goal

Finish V55 Hybrid readiness and genuine strategy signals through the existing Recommendations and Investor Signals workflow. Long-first routing must remain intact. Investor confirmation remains required before real Zerodha orders. The user does not want to manually coordinate ordinary development steps. Do not fabricate/backdate signals, place orders, publish tests to real investors, change broker settings, commit, push or deploy.

## Concurrent VS Code work: preserve it

- A resumable Hybrid historical prewarmer, task-751, is running in the VS Code/Antigravity environment. Do not stop it, launch a second prewarmer, or restart Django while it runs.
- Process IDs observed locally: 15348 and 14988 (`python.exe`, created 10:41:56 IST). Verify before any process action.
- Progress file: `%LOCALAPPDATA%\WiseInvestor\HybridCache\prewarm_progress.json`.
- Last observed checkpoint at 12:24 IST: `running`, 1,627/2,470 validated, 1,574 warmed this run, 6 failures (`APOORVA`, `ASSAMENT`, `IPRINGLTD:ReadTimeout`, `MAZDOCK`, `MUKESHB`, `NEAGI`), 3.88 sec/equity, ETA 54.5 min. This count used the old validator in the already-running process and is provisional.
- Cache directory: `%LOCALAPPDATA%\WiseInvestor\HybridCache`.

## Existing project facts from handoff and tests

- `Backend/apps/recommendations/hybrid_v55/features.py` has Kite history fetch/cache, NSE EQ reconciliation, V55 original snapshot and fallback feature builders.
- `forward.py` feeds original and fallback snapshots into `inspect_prefix`, routes Long first, avoids inherited `baseline` duplicate drafts and persists/logs publication errors.
- Hybrid gate remains `HYBRID_KITE_PIPELINE_ENABLED=False`. Keep it disabled until evidence supports readiness.
- Previous sampled parity: 28/30 exact feature matches (24/24 in 2023–2026), 30/30 entry decisions, 29/30 replay matches. Remaining cases are WHIRLPOOL and ZYDUSLIFE in March 2022 feature diffs and TORNTPOWER 2023-02-15 exit volume. Sampling alone does not validate all-universe live operation.
- Last reported Long session completed with 2,470 universe, 2 shortlisted (AMAGI, EMUDHRA), 0 trades and 208 missing/stale quotes after 230 recoveries.
- Publication was reported inactive: both org allowlists empty, no recommendation-access plans or UserSubscription records for AiNexTech. Verify current settings/database read-only before reporting. Do not invent paid subscriptions or broaden entitlements.
- Prior focused results: 85 V55/Hybrid tests; Django check clean (one silenced); 68 execution tests; 24 Flutter Signals/Hybrid tests. These predate strict-calendar changes. Run targeted checks relevant to actual edits.

## Codex edits already made in this workspace

- `Backend/apps/recommendations/hybrid_v55/features.py`: `validate_symbol_cache` now requires at least 200 daily closes, a caller-supplied expected session set, complete daily/session correspondence, 365-day 5m date correspondence, exactly 75 bars per included session and valid OHLCV. Cache loader rejects noncanonical dates/keys and non-numeric daily values. Historical 5m fetch checks timezone, order, alignment and OHLCV.
- `Backend/apps/recommendations/test_hybrid_cache_coverage.py`: 9 offline checks for complete cache, insufficient daily seed, missing sessions/bars, invalid OHLCV, calendar required/stale, listing-date handling, noncanonical key and malformed candle ordering/alignment.
- `work/hybrid-cache-validation-handoff.md`: notes the calendar integration need.
- These files were untracked before/at edit time as part of the user's dirty worktree; preserve all changes. Do not revert or “clean up” broadly.
- Tests last run after edits: `manage.py test apps.recommendations.test_hybrid_cache_coverage apps.recommendations.test_hybrid_features apps.recommendations.test_hybrid_forward --settings=config.settings.test --noinput` -> 46 passed, 0 failed. `manage.py check --settings=config.settings.test` -> no issues, 1 silenced.
- No Django restart or prewarm interruption was done.

## Important unresolved engineering issue

The running prewarmer may have imported the prior `validate_symbol_cache` implementation. Its progress count is therefore not certified by the stricter checks. More importantly, `validate_symbol_cache` now requires a per-symbol verified `expected_sessions` calendar and optional `listing_date`, but the handoff identified no verified complete session calendar source in the repository. Do not derive expected sessions from existing cache because that cannot detect absent daily and intraday dates. Search existing calendar data/code and NSE holiday source already present locally. Establish a deterministic, complete session set for the exact coverage interval and listing date before claiming cache validity. Do not guess holidays or listing dates.

At present the `prewarm_universe` implementation in `features.py` still calls `fetch_symbol_history` and increments `warmed` without invoking the stricter validator. The report/progress updater lives in the VS Code task/session, not an identified repository command. Find and inspect that exact worker/script before changing it. Coordinate shared-file edits by checking `LastWriteTime`, process start and progress. Any integration must resume safely and must not overwrite currently active files/process state.

## Best next steps

1. Read `AGENTS.md`, `README.md`, `DOCUMENTATION.md`, `work/AGENT_HANDOFF.md`, this handover, and `.agents/workflows/wiseinvestor-release.md` before coding. Preserve prior edits.
2. Read progress JSON and verify task-751 PIDs. Report current status first.
3. Read-only locate actual prewarm worker invocation and calendar source. Do not run another worker.
4. Audit existing NSE calendar coverage and date range. Daily history starts at 2015-01-01, but listing date may be later. EMA200 needs 200 closes. Resistance/EMA features need the defined 365-day history. `build_original_snapshot` uses an 85-calendar-day window and rejects missing required sessions/bars.
5. Resolve validation integration minimally and add tests only when needed. User previously asked for tests and verification, so targeted tests are authorized.
6. After current prewarmer finishes, revalidate every mapped NSE EQ token with the strict calendar and report valid/invalid/missing separately. Retry only failed symbols through the resumable task.
7. Keep Hybrid live gate disabled until full provenance, cache and market-open checks pass. Full all-universe / live market verification cannot be proven by offline tests alone.
8. Check actual service state before any restart. Current earlier report said 8000/5173 healthy, but verify before claiming.
9. Update `work/AGENT_HANDOFF.md` with evidence, not estimates.

## User's separate Colab question

User tried pasting natural-language instructions into a Python code cell in Colab and got SyntaxError. Clarified it was prompt text, not executable code, and user chose to defer Colab. Do not spend effort on Colab unless they ask again.

## Codex 6.3 Astra “35m limit” question

No verified current rate/reset data was available. Do not promise a duration or that higher reasoning automatically consumes the limit in 35 minutes. Explain that usage depends on plan, model, workload and current service quota. Recommend one bounded task (review current prewarm integration/calendar, no edits to active worker) instead of repeatedly restarting agents. The existing VS Code task is already doing the long-running download.

## Relevant links

- Long RA: `http://127.0.0.1:8000/o/ainextech/workspace/v55/`
- Hybrid RA: `http://127.0.0.1:8000/o/ainextech/workspace/strategies/v55-hybrid/`
- Strategy desk: `http://127.0.0.1:8000/o/ainextech/workspace/strategies/`
- Kite Connect: `http://127.0.0.1:8000/o/ainextech/workspace/kite-connect/`
- Investor portal: `http://127.0.0.1:5173/p/ainextech/login`
- Backend health: `http://127.0.0.1:8000/api/v1/health/`
