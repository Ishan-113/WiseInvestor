# V55 Nifty paper opening checklist

This lane is separate from V55 Long and Hybrid. It uses six NIFTY option contracts, one weekly or monthly expiry, and paper positions only. The strategy has no EMA200 gate. Do not infer a fill from candles or replay a missed quote.

## Before the next regular NSE open

- [ ] Use a local development checkout based on `06a8093`; leave any existing shared server running.
- [ ] Confirm the organization has a current, same-organization local Kite market-data login and at least one active, verified research analyst. Do not paste or print the token.
- [ ] Review paper limits and configuration with Sir. Default controls are ₹100,000 capital, 50 bps concurrent planned risk, 150 bps spread, 5 bps per-fill slippage and 20 bps per-side charges.
- [ ] Run the labeled fixture workflow: `powershell -NoProfile -ExecutionPolicy Bypass -File .\work\start_nifty_paper_capture.ps1 -Fixture`.
- [ ] Keep the fixture report labeled synthetic. It proves only that decisions, quote depth, completed-bar timestamps and paper fill/stop/exit fields serialize; it proves no market behavior.

## Opening capture

1. Before 09:30 IST on an NSE trading day, run:

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File .\work\start_nifty_paper_capture.ps1 -OrganizationSlug <organization-slug>
   ```

   Optional interpreter override: add `-PythonExe <path-to-python.exe>`. The script runs a read-only preflight and starts exactly one local server bound to `127.0.0.1:8767` with `--noreload`. It requires a persistent SQLite database inside this Backend checkout and refuses production settings, a missing or cross-organization Kite session, a non-trading day, an elapsed selection window, an unapplied Nifty migration, an already active Nifty session, or a port already in use. It disables the existing equity auto-scan only in the launcher process and does not restart any shared service.

2. Sign in as the verified research analyst, open the printed `/o/<slug>/workspace/strategies/v55-nifty/` URL, choose weekly or monthly and all three moneyness positions, then start Paper Scan between 09:15 and 09:30 IST. Keep that authenticated tab open; its 13-second polling cycle performs read-only quote/candle requests.
3. Verify the frozen basket contains CE and PE ITM/ATM/OTM contracts at one selected expiry, with actual master tokens, lot size and tick size. Selection uses the first successful fresh NIFTY quote and the current NFO instrument master. If the master is incomplete, duplicate or stale, keep the basket blocked.
4. Review each contract's finalized completed candles and exact rejection/confirmation reason. For each poll, the report records decision time, quote/trade timestamps and freshness, all returned bid/ask depth levels, spread, and the completed candle boundary. A stale or missing quote/candle remains an explicit rejection.
5. Treat a trade as a simulated entry only when the report has its observed post-confirmation quote, paper fill, lots/units, stop, target and entry timestamps. Exits require a later observed bid and show exit time, reason, charges and simulated P&L. Missing post-trigger bids leave positions unresolved.
6. Continue observation through 14:30 IST; if the time-exit bid is missing, label unresolved. Export the PAPER JSON report, and review the six-contract record. Do not call the result a live trade or compare it with an equity fill ledger.

## Paper-only boundary

The Nifty route accepts only Start, Observe and Stop. Existing focused coverage rejects forged `submit_order` and `publish` actions and verifies that the Nifty flow creates no `BrokerOrder`, `TradeExecution`, Recommendation or investor strategy assignment. The launcher also forces the existing equity auto-scan off for its child process and refuses automated execution. Do not use neighboring equity, publication or order pages for this run.

## Stop conditions and evidence gaps

- Stop the run if the session is cross-organization, instrument tokens/expiry/lot/tick do not match the current master, the page reports stale observations, or the browser loses its authenticated session.
- If the 09:15–09:30 selection window or 09:35–14:25 entry window (mandatory 14:30 square-off) is missed, record no backdated fill; wait for the next session.
- Synthetic fixture evidence is not genuine opening readiness. Genuine decision-time quotes, paper fills and exits remain unverified until this prospective capture is completed. Full backend/Flutter release checks are outside this Nifty-only workflow.

## Dec 30 late-evening v2 verification

25/25 current Nifty tests passed and synthetic capture completed. Actual scoped Kite after-close NFO master HTTP 200, 1,639 NIFTY option rows; weekly Jan 5 and monthly Jan 25 each permit a hypothetical six-contract basket; six option quotes returned positive prices. This is after-close transport evidence, not the Dec 31 basket or opening validity. Current local root Python executable is .venv\Scripts\python.exe (do not assume Backend/.venv exists). A fresh scoped Kite session and analyst PAPER Start between 09:15 and 09:30 IST remain required. Current strategy is options-v2; last entry boundary 14:25, square-off at 14:30. No real order or public deployment.
