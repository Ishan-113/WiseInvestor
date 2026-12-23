# WiseInvestor Development Documentation

This is the shared development log for **Ishan** and **Mayank**. The [README](README.md) is the guide to the project and local setup; this file records what changed, when it landed, and how it was checked.

- **Merged baseline:** through 22 December 2026 (IST), at [`278123a`](https://github.com/Ishan-113/WiseInvestor/commit/278123a). The baseline combines both contributors' work. Dates come from Git and the dated README notes; earlier entries are deliberately not assigned to either contributor without a reliable record.
- **Daily log:** starting 22 December 2026, record new work under its date and under Ishan or Mayank. Record joint work once under **Shared**. The first entry references the same cutoff rather than duplicating the baseline.

## Merged baseline

| Date (IST) | What landed |
| --- | --- |
| 28-30 Nov 2026 | Established the repository, Django backend and Flutter frontend. Added organizations, tenant-scoped broker filters, Flutter authentication, investor dashboard, shared themes, responsive navigation and reusable UI components. (`e04ecb5`, `786ef40`, `946ecca`, `22d769c`) |
| 1-4 Dec 2026 | Added investor trading and recommendation workflows, organization-scoped password recovery, permission-based admin navigation, analyst workspaces and public analyst directories. Integrated research administration and corrected published recommendation visibility. (`88502c1`, `51a1df4`, `a14b5dd`, `c800cb2`, `5553fcb`, `2053e39`) |
| 5-8 Dec 2026 | Unified portal theming, role-based sidebars and the analyst workbench. Refined mobile execution layouts, strategy legs, instrument-based lot/share conversion, estimated strategy value and investor navigation. (`01de5dd`, `eee4aa4`, `a1c0f87`, `f110b8e`, `1e4d04f`, `afc4224`) |
| 9 Dec 2026 | Added organization selection to login and connected the public Information Hub to that organization. Added organization-managed pages, FAQs, announcements and risk disclosures. (`5da2862`, `b5943a4`) |
| 10-11 Dec 2026 | Expanded multi-broker wiring and organization isolation, enforced share units for equity and 24-hour IST windows, and added per-user Zerodha Kite credentials, callback and account sync. (`8d61ea0`, `a21f7dc`) |
| 15-18 Dec 2026 | Added broker adapters and workspaces, improved SMTP/OTP error handling, and expanded Zerodha and Dhan quote/order adapter support. Centralized the brand palette, simplified broker setup and loading of order legs, and added verified assigned-IP routing for guarded Zerodha orders. (`a93e4fb`, `3d04705`, `a77b9f3`, `b2eb939`, `20c73e7`, `a61cab0`, `09469a4`, `39fda12`) |
| 19 Dec 2026 | Imported Kite instrument metadata and NSE derivatives, made analyst quotes available locally, hardened mapping and order preflight, surfaced rejection reasons, added hosted broker scaffolding and guarded after-market order handling, and improved dashboard/order-review UI. (`7b0d024`, `7e81660`, `7b7ef60`, `504fed0`, `8ae917c`, `7808b3f`, `80dc814`) |
| 20 Dec 2026 | Integrated V55 scanning, journals, paper recommendations and manual investor paper fills. Added guarded automatic publication of paper signals and a separate per-organization recommendation auto-publish toggle. Improved responsive authoring/recommendation screens, tenant permissions and paper data validation. Guarded local Dhan equity orders and made analyst price lookup on demand instead of storing LTP in the instrument master. (`b8dc3dd`, `2b50449`, `eb5d6b9`, `ce9b646`, `c5a0861`) |
| 21 Dec 2026 | Added independent V55 subscriber settlement, partial exits, cost estimates and four virtual wallets. Improved instrument/category validation, quote retry/staleness, portfolio refresh, Zerodha order confirmation and mock exit checks. Simplified the then-existing Market catalog to metadata only. Added scanner diagnostics, graphite/teal Django styling, broker-specific setup guides/local pilots, investor profile fixes and order-review polish. (`016db8e`, `5159997`, `6e8ac91`, `70c7cb3`, `0c3aa63`, `33b476c`, `4204949`) |
| 22 Dec 2026 | Moved V55 into **Strategies** for both analysts and investors; the investor paper feed now loads there, not on Recommendations. Moved the local analyst/V55 Kite connection controls to **Super Admin** while retaining on-demand analyst quotes. Removed Market and Watchlist from the investor UI and their dashboard requests; existing backend records were not deleted. Restored the subtler graphite/teal glass treatment and kept Portfolio at the top. (`278123a`) |

### What the merged baseline supports

- **Investor:** organization-aware registration/login and OTP; portfolio, broker connections, recommendations, Strategies (paper trading), My Trades, account/profile and Help & Support. Booking a paper fill is separate from submitting a broker order.
- **Research Analyst:** organization-scoped authoring, multi-leg recommendations, review/publish, history, import, workbench and V55 Strategies. The analyst can request a quote for a selected instrument, but does not manage the platform's local Kite quote session.
- **Organization Admin:** manages the organization's members, analysts, public information and publishing settings. Recommendation visibility and entitlements are enforced separately from publishing and execution. Live payment checkout is not implemented.
- **Super Admin / Django Admin:** platform administration and instrument reference data. Local analyst Kite setup lives at `/superadmin/kite-connect/`. This is separate from an investor's Zerodha broker connection. One configured instrument API key does not provide independent simultaneous Kite authorizations for several organizations.
- **V55 paper trading:** entry window 09:30-09:40 IST. The four virtual wallets (INR 20,000, 1 lakh, 3 lakh and 5 lakh) size independently under a 0.5% risk budget and a three-entry daily limit per wallet. Subscriber monitoring and settlement are tracked separately from the strategy position. This does not place live orders.

### Verification and handoff limits

- Historical reports are not full-suite checks of the current commit. See the [20 Dec bug log](docs/bug-log-2026-12-20.md) and [21 Dec review](LOCAL_REVIEW_2026-12-21.md). On 22 Dec, focused Django and Flutter checks covered V55 access, navigation and the paper feed; the broader mocked order-error test still needs review.
- The instrument preflight failure documented on 19 Dec was fixed and tested with a mocked mapping failure; that was not proof of a live fill. Historical database repairs were local, not shared changes.
- Use mock broker tests by default. Passing connection, routing or preview tests does not establish live broker readiness. The mock MIS/CNC exit checks do not provide automatic protection for live entries. Check the [broker setup comparison](docs/brokers/BROKER_SETUP_COMPARISON.md) for broker-specific limits.
- Pulling Git synchronizes code and documentation, not `.env`, credentials, broker sessions, enabled organization pilots, SQLite data or local V55 journals. Use the [local handoff](docs/brokers/LOCAL_DEV_HANDOFF.md) for setup, migrations and smoke checks. Back up an existing local database before migrations.

## Daily log

### 23 December 2026 (IST)

#### Mayank

- **V55 opening incident (09:42 IST):** Local worker launched at 07:39, but had no current report by the 09:40 cutoff; the exact stalled stage could not be established because the original worker had no intermediate progress logs. This was not a verified zero-trade session. Added bounded wall-clock waits, optional 09:25 prior-history prefetch, opening-only 5-minute candle requests, history reuse, timestamped progress, timing and sanitized failure-stage logging. A delayed scan now explicitly displays that the live review window has closed. Entry rules and risk controls unchanged. A separate read-only audit using later quotes plus today's completed opening candles covered a universe of 2,459, had 271 missing/stale quotes, shortlisted 3 and found 1 simulated opening entry in 28.7s; it was not the original live run and no order was placed. Restart only after safe checks and confirm the next morning's actual scan before claiming readiness. Verification: 11 focused regressions passed (scanner evidence, prefetch reuse, bounded waits, delayed-report display, scoped scheduler, stale/duplicate review guards, account sizing and subscriber settlement). The broader run was interrupted by a desktop reconnect, so this is not a full-suite pass. Operational checkpoints (IST): 09:05 service and scoped-session checks; 09:32 verify first report or updated scan progress; 09:42 confirm processed-through time and measured outcome. If the first report is delayed, do not extend the 09:40 review window or treat a later replay as a live fill.
- **Historical V55 trade ledger:** Investor Strategies now opens all 690 closed simulated trades from the original SMA9 0.20%-cost archive. The bundled JSON contains only simulated symbol/date, entry/exit/partial/stop/target/quantity/reason/net fields, plus source hash and provenance. It reconciles to 285 wins, 405 losses, 520 traded dates and INR 204,875.13 rounded-row net (original unrounded total INR 204,875.04). The source archive has survivorship and in-sample selection bias; it was not reproduced on Kite and is not a real order history. The app shows this before the chart and on the ledger. Desktop table, mobile cards, search by symbol/date, win/loss filters and pagination. Ledger reconciliation and both desktop/mobile widget tests passed; existing seven strategy screen tests passed in the initial run.
- **Broker setup:** Matched the Zerodha return page to the app's teal theme. Back to WiseInvestor focuses the original tab where possible and attempts to close only the callback tab, with a manual fallback. No extra tab is opened. Reconnecting the same authorized Zerodha identity can reuse a removed account within the same user and organization; active and cross-organization links remain blocked. Historical order records are retained.
- **Strategies UI:** Organized the analyst scanner and investor views for desktop and small screens. Collapsing V55 no longer moves the page to the center. Added compact prices, watchlist and scanner evidence, distinct simulation labeling, a historical equity curve and an outcome breakdown. The curve comes from 690 archived trades from the original SMA9 simulation; Kite did not reproduce it. Do not present it as live performance or as validation of the current scanner.
- **Human-reviewed V55 entries:** A fresh, non-duplicate signal can become an analyst draft with a share ceiling, then go through existing approval and publishing. An eligible investor can open the same order review used for Recommendations. Only the investor's confirmation submits one regular NSE MIS buy limit. Reviews expire, reject cross-workspace or unsupported orders, and block duplicate submissions. No live strategy automation or attached exits.
- **Sizing:** The confirmation reads the selected Kite account's available equity cash (capped at net equity funds less collateral), applies 0.5% planned risk, reserves a modeled 0.20% entry-value buffer, floors to whole shares, and caps size by cash and the approved ceiling. Refreshes or rejects an expired or unsafe sizing review; never increases the confirmed quantity. Deposits and virtual wallets stay separate.
- **Exit alerts:** Investor Strategies reads Kite fills and the remaining NSE MIS net position while the page is open. It flags the stop, target or a completed 15-minute close below SMA9 when the required data is available. Unverified prices and mixed positions do not generate signals. Alerts do not submit, amend, or cancel orders and are not a protective stop, an attached target, or a background phone notification.
- **Local handoff:** Keep your database, broker sessions, environment and Kite credentials local. A local development database on the prior baseline should already have organizations migration 0009; back it up before applying any pending migrations. The organization-scoped Kite market-data login in Super Admin is separate from the investor's trading account. Renew the morning data login after 06:00 IST before the 09:15-09:30 scanner start window, and keep Django running. Approval and investor confirmation must occur while the signal is still fresh.
- **Verification:** Use broker fixtures for sizing, stale reviews, chart and exit alerts. No live order, real fill, or live exit was tested.


### 22 December 2026 (IST)

#### Shared

- Established the merged baseline above at `278123a`. New work goes in this daily log.

#### Ishan

- Started this shared documentation and linked it from the README.
- **Merged:** Audited WiseInvestor screens and workflows. Strategies stays accessible when the portfolio dashboard request fails; late recommendation responses no longer replace the current detail; V55 retains the last known paper fills during refresh failures. The recommendation API enforces instrument/category matching, and local Super Admin makes the Kite session scope explicit and blocks reconnect during active paper monitoring. Verified with offline regression tests; no live orders or broker sign-ins.
- **Merged:** Switched native Django Admin display and input to IST while retaining UTC storage, and explained the required Organization Code. Simplified investor navigation, moved non-Kite broker setup into full pages with numbered steps and aligned copy fields, fixed internal Mock authorization, and added confirmed removal of disconnected broker links without deleting order history. Verified with 56 Flutter tests and 31 Django tests. No live orders or broker logins.
- **Merged:** Used the possessive workspace title and replaced the Zerodha-first onboarding action with one Connect Broker button that scrolls to the full broker catalog.
- **Merged:** Matched the non-Kite broker setup layout to Zerodha's numbered cards. Each provider's instructions, inputs and actions now live in their own step. Dhan and hosted OAuth unlock verification once sign-in is ready; Mock remains simulation-only, and unconfigured Upstox remains a setup preview.

- **Merged:** Extended V55 paper automation with guarded local auto-start, the Analyst Review Queue, read-only previews, and an isolated ₹20,000 replay. See [V55 paper setup](docs/v55-paper-automation.md).

- **Merged:** Added optional V55 hosted review in Zerodha Kite for individually reviewed fresh signals. The account holder submits in Kite; paper entries, exits and wallets are unchanged. No stop or target order is attached. Verified with mocked broker access.
- **In this changeset:** Made registration retries recoverable for the same unverified email and eligible organization. Retries respect the OTP resend cooldown and do not create a second account or membership. Investor sign-in now checks the password first, then requires the emailed code for that sign-in challenge; email-only OTP sign-in is no longer available.
- **In this changeset:** Added a guest preview that uses the real investor dashboard layout with clearly labeled demo data and no account or live broker session. The dashboard's empty broker state now says **Connect Broker** rather than selecting Zerodha for the investor.
- **In this changeset:** Added tinted Silver, Gold and Platinum placeholders. Eligible investors choose a tier after verifying registration; signing back in resumes an unfinished choice. The app stores and displays the choice per organization membership. Migrations `0007_signup_plan` and `0008_existing_investor_signup_plans` add storage and mark qualifying existing investors without a tier or active subscription for selection. Staff and investors with an existing active subscription are not included in the backfill. The choice is not a checkout, a charge or a paid entitlement.
- **In this changeset:** When an eligible investor chooses a tier, WiseInvestor reserves an active, unused static IP from that organization's inventory if possible. Existing eligible investors are backfilled by migration `0009_static_ip_requests` without replacing existing assignments. If no IP was assigned, Account offers an idempotent request. Authorized organization admins see pending requests at the top of the organization dashboard and the IP inventory; the alert clears when an IP is assigned. The investor sees only the public IP, not proxy configuration. Assignment does not register or verify the IP with the broker, provide routing credentials, or place orders.
- **Verification:** Focused Django checks cover allocation, exhausted inventory, organization isolation and the org portal request-to-assignment flow. Focused Flutter tests cover the plan picker, subscription display, Account IP status and requests (including an organization change during a request). Back up the local development database before applying migrations; do not copy another developer's database, credentials or broker sessions.


#### Mayank

- **Merged** (`336a158`): Added organization-scoped, read-only Upstox registered-IP checks and the callback URL to setup metadata without exposing app credentials. Added investor setup guidance for Upstox, Angel One and Shoonya; checks do not place orders or prove live routing. Updated broker setup docs and tests.
  Verified: Django `apps.brokers.tests_hosted_login` (7 passed); Flutter `production_broker_integration_test.dart` (21 passed).

## How to add an update

Add the latest date at the top of **Daily log**. Under your own name, write what changed, how it was verified and what remains open. Link the commit or PR when available. Use **Shared** once for joint work. Mark unmerged work **Local only** or **In review**; update it to **Merged** once it lands. Do not put credentials or customer data in the log.

~~~markdown
### DD Month YYYY (IST)

#### Ishan

- [Merged / In review / Local only] What changed and why. Commit or PR: ...
  Verified: ... | Follow-up: ...

#### Mayank

- [Merged / In review / Local only] What changed and why. Commit or PR: ...
  Verified: ... | Follow-up: ...
~~~

### V55 server-owned trade history (23 December 2026 IST)
- The unchanged 690-row SMA9 historical simulation JSON now lives in Django rather than Flutter assets. The authenticated read-only V55 ledger API serves it separately from daily strategy records.
- The existing worker keeps a separate atomic JSON journal per organization and date. Daily history reads those journals, retains prior dates, includes entry/exit and observed timestamps, and distinguishes incomplete/missing scans from completed zero-trade sessions. No sample rows are included.
- My recorded broker fills separately reads the signed-in user's V55 exchange trade records, excluding locally synthesized FILL- IDs; external/manual exits not synced to the app are not inferred. No order submission, broker access, or migration is added by this feature.

- Equity curve points and card metrics are now sourced from the server archive. The original trade rows remain unchanged. The personal forward-test view reads existing PaperFill records including virtual wallet, entry time, quantity and settlement; no private records are embedded in the frontend or Git.

### Shared strategy performance (23 December 2026 IST) — Mayank, local only
- Added shared schema v1, tested weekly NIFTY option symbol parser, atomic per-day export and trade-level summary builder. Separate backtest and private, organization/user/wallet-scoped forward exports. No empty daily files, no duplicate counts; missing sessions and DB/export discrepancies are flagged. Unavailable charges and net remain null. Percent drawdown needs a known starting balance. Entry turnover is not peak capital deployed.
- V55 original 690-trade archive exports into 520 daily files; original frozen engine was rerun on the same archive (690 trades, ₹204875.04 full-precision, ₹204875.13 sum of rounded ledger). October 2026 slice: 22 trades across 13 traded dates, ₹-2912.97 net; exporting twice retained the same files/count. This is an in-sample reproduction, not new independent validation. Trade-level max drawdown is computed separately from day-end drawdown and happens to equal -₹19,183.45 in this archive.
- Existing closed V55 PaperFill records are exported from DB after settlement commit, with final local scheduler catch-up after 15:30 IST. Re-export any historical date using management command. No order placement or strategy rule changes. Actual exchange fills remain a separate view; paired external/manual exits are not inferred.
- Management commands: manage.py strategy_performance export --mode backtest; manage.py strategy_performance export --mode forward --date YYYY-MM-DD --organization <id> --user <id> --wallet 100000; manage.py strategy_performance summarize --mode forward --organization <id> --user <id> --wallet 100000. Final catch-up: manage.py strategy_performance export --mode forward --date YYYY-MM-DD --all. Use --settings=config.settings.dev locally; production can schedule the same read-only command with a durable volume, no deployment configured here. The default storage is the server's local WiseInvestor/performance directory; set STRATEGY_PERFORMANCE_ROOT in Django settings for another server-managed location.
- New Strategies → Daily performance comparison, common date range, fixed INR 100,000 comparable forward-test scope, expandable dated order table and single equity curve; max drawdown retained as a metric. Dhan Trend's 22 rows are only acceptance fixtures (gross ₹19821.75, win rate 54.55%, PF 2.10, max DD ₹-5973.50); they are not imported to customer records. This checkout has no Dhan Trend trading webhook/DB source. No actual live order, payment or broker request.

- Strategies overview now uses a highlighted equity panel, visual KPI tiles and one primary Daily performance action. Removed the redundant historical trade ledger dialog; all 690 records and original entry/exit, SL, TP, partials and exit reasons remain accessible in expandable daily history. Daily scanner and broker records remain distinct. No backend or execution changes.


### V55 operations and reporting reliability (23 December 2026 IST) - Mayank
- Strategies now displays scanner progress, processed-through timestamp, last completed session, checked/shortlisted/entered counts, and every shortlisted symbol with the actual reason for entry or rejection. The scanner saves the exact watchlist in its journal and progress sidecar. Existing journals infer the shortlist only when final breakout-stage symbol count matches the recorded shortlist; otherwise the UI marks it unknown. No strategy thresholds, signals or order placement logic changed.
- Added authenticated GET recommendations/v55-operations/ scoped by active organization and signed-in user; historical dates can be selected. Readiness checks local scheduler state, exact scoped market-data session metadata, eligible analyst and calendar. This does not verify live quotes or a tomorrow login. No credentials are exposed.
- Trade lifecycle reads existing executions, broker order records and non-synthetic exchange fill IDs; distinguishes published signal, unconfirmed/submitted entry, partial/full entry fill, rejection and cancellation. Entry risk excludes fees. Realized live profit and closure remain unverified unless attributable exits exist; closed reference-account simulations are separately reported. Existing exit alerts remain advisory.
- Daily backend operations report saved atomically to STRATEGY_PERFORMANCE_ROOT/operations/organizations/<org>/daily/<date>.json and private/<org>/<user>/daily/<date>.json under operations. Local scheduler exports after 15:30 IST and refreshes every five minutes while running after close. Production: schedule manage.py strategy_performance export-report --date YYYY-MM-DD on the server (durable volume); backfill missed dates using the same command after close. No external broker requests. User-facing Daily performance remains a separate DB-backed archive.
- Replaced fixed chart axes with scaled equity plot and removed the redundant Test details accordion and old standalone historical ledger. All original 690 trades, 520 dated export files and cost details retained. Server-owned Kite comparison cites 194 completed vs 690 archive, 155 matched date-symbol keys, 535 archive-only, 39 Kite-only; separate periods and one unresolved early exit; replay is not matched independent validation. Data coverage is reported, not implied by omitted session dates.
- Fresh checkout setup: run manage.py check and strategy_performance export --mode backtest --settings=config.settings.dev once to create the 520 daily export files. Use local credentials and database, never copy another user's reports or sessions. Restart both local services when no scan or unresolved order is active. No new migrations for this changeset.

- Verification: Django system check clean; 20 existing targeted backend tests passed, and all five operations tests passed after correcting the scoped broker fixture. All 13 targeted Flutter widget tests passed, including phone/desktop shortlist, date filters, historical records, and order-review regression. Local restart guard found no active scan, unresolved execution, open order or unsettled simulated trade. New operations API requires authentication. After-close and next-session checks remain scheduled; no assertion of market-open connectivity or live profitability.

- Live browser smoke check displayed the exact three-stock shortlist and 2,459 checked records; polished the completed-journal label and fitted equity-axis range to real server-provided observations. Nine focused UI tests passed after this final polish.
