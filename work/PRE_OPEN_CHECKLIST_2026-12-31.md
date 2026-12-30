# Intuvane Pre-Open Checklist — 2026-12-31 (IST)

## 1. Before 08:45 IST — Environment & Session
- [ ] Confirm **one** Django backend (`127.0.0.1:8000`, `runserver --noreload`) and **one** Flutter preview (`127.0.0.1:5173`) are running with zero duplicate worker processes.
- [ ] Verify `trading_day(dt.date(2026, 12, 31), automatic=True)` returns `True` (already verified `True` on `2026-12-30`).
- [ ] Verify Org `8` (`ainextech`) Kite Connect session is authenticated and fresh at `http://127.0.0.1:8000/o/ainextech/workspace/kite-connect/`. If expired, account holder reconnects once manually in the RA portal.
- [ ] Confirm active flags in `Backend/.env`:
  - `HYBRID_KITE_PIPELINE_ENABLED=False` (keep off until owner approval + live stream parity pass)
  - `HYBRID_TRADE_REVIEW_ENABLED=False` (keep off until owner/compliance approval)
  - `HYBRID_OWNER_PREVIEW_ENABLED=True` + `HYBRID_OWNER_PREVIEW_ALLOWLIST=8:<authorized-owner-email>` (read-only owner preview only; `execution_enabled=False`)
  - `HYBRID_LATE_ENTRY_RESEARCH_ENABLED=False` (default off; enable only after owner review)
  - `V55_KITE_STREAM_ENABLED=False` (default; note cold 300-candidate REST floor is `108.00s > 90s` deadline — enable stream only for controlled live-data validation with exact historical confirmation)

## 2. Before 09:00 IST — Cache & Manifest Integrity (Owner: Lillyput for MTF recovery)
- [ ] Confirm `strict_eligible_2026-12-30.json` / `2026-12-31` manifest counts (`mapped`, `eligible`, `ineligible`, `missing`) are intact and NOT overwritten by unit tests (protected by `Backend/config/settings/test.py` audit hook).
- [ ] Record Lillyput's latest MTF recovery status (`217` `missing_60m_365d` + `1` `unmapped` out of `1,126` cohort as of `2026-12-30`). Do **not** run bulk historical downloads during `09:20–09:45 IST`.

## 3. 09:00–09:25 IST — Arm Coordinated Scanners
- [ ] Verify no stale `.lock` files exist from `2026-12-30` (never delete an active lock; inspect PID first).
- [ ] Arm **V55 Long** at `http://127.0.0.1:8000/o/ainextech/workspace/v55/` → **Start scan** (waits for `09:25` prefetch and `09:30` opening quotes).
- [ ] Arm **V55 Hybrid** at `http://127.0.0.1:8000/o/ainextech/workspace/strategies/v55-hybrid/` → **Start scan** (reuses Long's immutable shared opening snapshot via `SharedMarketData`, zero competing quote batches).

## 4. 09:30–09:45 IST — Live Opening Evidence to Observe
- [ ] Confirm `09:30` shared opening snapshot publishes once (`attempted`, `fresh`, `stale/missing`, `recovered`, disk load `< 0.5s`).
- [ ] Confirm both scanners independently report:
  - Total mapped universe (all symbols including newly listed IPOs like `ANJALILAB`, `SDE`, `SUPREET`)
  - Valid / eligible vs ineligible (`< 200` sessions) vs missing/stale (never counted as `no_signal`)
  - Shortlisted, rejected (with exact reason), and entered counts
- [ ] If `V55_KITE_STREAM_ENABLED=True` is tested, treat WS strictly as an **advisory watch/ordering feed** (live midday `2026-12-30` proof: `31.3%` multi-trade volume jumps, `2/15` exact 5m OHLC). Every authoritative decision must consume finalized REST candles (`stream_matches_history` / `RestConfirmationQueue`).
- [ ] Verify conservative pre-filter + REST budget: realistic shortlists (`n=19`: `16.99s`, `n=50`: `44.70s`) fit the `90s` deadline; any `n > ~100` (e.g. `300`-stock stress: `108s`–`268s`) must explicitly surface `unresolved` symbols and never claim complete coverage.
- [ ] Verify `opening_end=start+15m` quote-timestamp guard: quotes timestamped before `09:30:00 IST` (e.g. `650` on `2026-12-30`) remain `missing_or_stale` (`quote_timestamp_before_opening_end`), never `rejected`.
- [ ] **Do NOT** restart Django or run bulk cache backfills while either scanner is active.

## 5. Stop Conditions
- Immediately stop/hold Hybrid evaluation if: Kite session expires/rotates mid-session, `stream_disconnected_or_gap` occurs on a watched symbol, `official` candle parity fails, or opening readiness exceeds `09:40 IST` (`offset >= 25`).
- Retain all journals and `.attempt-<n>.json` files untouched for post-session review.
- **No real orders or public investor publication** without explicit owner approval and personal investor order submission.

## 6. Rollback Instructions
- **Pre-open rollback (no active scan):** Revert only `Backend/apps/recommendations/hybrid_v55/forward.py`, `watch_prefilter.py`, and `test_watch_prefilter.py` to `HEAD` (`72d1f79`), keeping `Backend/config/settings/test.py` (`02-test-cache-isolation.patch`) and `Backend/apps/recommendations/v55/paper.py` (`from pathlib import Path`).
- **Mid-session rollback:** **Do NOT** restart Django or delete `.lock` files while V55 Long or Hybrid is active. Use the RA workspace **Stop scan** control, wait for natural lock release, and archive any partial journal before switching revisions.
- **Flag safety:** Ensure `HYBRID_KITE_PIPELINE_ENABLED=False`, `HYBRID_TRADE_REVIEW_ENABLED=False`, `HYBRID_LATE_ENTRY_RESEARCH_ENABLED=False`, and `V55_KITE_STREAM_ENABLED=False` in `Backend/.env` (UTF-8 **without BOM**).
