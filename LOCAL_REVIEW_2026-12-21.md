# WiseInvestor local review • 21 December 2026

Base commit **c5a0861** on main. Review notes from before publication. The final catalog change supersedes the earlier quote retry behavior.

## Subscriber dashboard and Market

- Refresh the portfolio after returning from Kite setup, syncing the broker or returning from Account. Ignore an older portfolio response if a newer refresh started. Keep successful portfolio data when another dashboard request fails.
- Load the instrument catalog separately from index quotes. Show catalog-only mode for a Kite market-data permission denial and skip redundant quote requests. Preserve the ability to search and refresh after a change of plan.
- A rejected API token now requires reconnecting. The backend checks that the failed session is still current before changing its status. An API permission denial leaves the account connected.
- Local checks found one connected broker and 10,388 catalog records, served in pages. The subscriber API returned MARKET_DATA_PERMISSION_REQUIRED. Live prices are unverified. Portfolio performance history and daily change remain unavailable without source data.

## Analyst and broker setup

- Keep the Super Admin instrument list reference-only. Fetch the selected contract's market price separately, distinguish stale prices and support entry-based estimates. Provide local analyst Kite login and quote retry without abandoning the recommendation form.
- Filter products and exchanges when switching categories. Validate the selected instrument and exchange on the server. Translate legacy NRML equity recommendations using intraday or delivery validity. Keep credential masking while explaining invalid products.
- Simplify the callback page, remove the installed-app link and automatic close, add copy feedback and manual fallback, and add dashboard navigation after Kite setup.
- Show each leg's entry, take profit and stop loss before execution. The separate mock exit preview tests MIS stops and target conversion, and CNC two-leg GTT scenarios. Review the offline replay command, partial-fill handling and gap scenarios. **Confirm & Place All can still submit real entries without automatic exits.** No live exit monitoring has been deployed.

## V55 paper trading

- Keep collecting prices for subscriber positions after the original strategy exits. Reconcile subscriber exits and P&L independently using the published levels.
- Add separate virtual balances for ₹20,000, ₹1 lakh, ₹3 lakh and ₹5 lakh, with wallet selection and position sizing. Group the Kite and paper trading buttons.
- Review migrations 0005_subscriber_settlement and 0006_virtual_wallets plus the new settlement and wallet modules. Include untracked files in the review. Back up local data before applying migrations elsewhere.

## Handoff

- An earlier Flutter run passed 44 tests covering API repositories, market and watchlist, dashboard and broker integration. Earlier checks covered Django execution, workbench and quote flows, Chrome copy/paste, exchange switching and button spacing. These were targeted runs.
- Restart the Flutter development build, then check the portfolio after reconnecting and after Sync Portfolio. Verify search with denied quotes, then refresh using a quote-enabled subscriber API app. Test exits only through the mock preview.
- AiNexTech quote enablement, Dhan setup and mappings, local data and broker sessions are machine-specific. Exclude credentials and local databases. No live trades were placed during these checks.
- Market follow-up: hot-restarted the running Flutter web app. A quote permission denial now shows a catalog-only caption without the orange Retry banner. All 16 focused Flutter tests passed, including a widget test with a denied quote request and visible RELIANCE row.
- Market catalog now uses instrument metadata only for browsing and search. Featured NSE equities appear first, zero-prefixed codes stay searchable, and three benchmark names are shown as references. Removed price columns, movers, detail charts, indicators and session summaries. Dashboard and standalone watchlist feeds remain separate.

- Final catalog checks passed 16 focused Flutter tests and local sorting and search checks. The broader run exhausted memory.
