# WiseInvestor Development Documentation

This is the shared development log for **Ishan** and **Mayank**. The [README](README.md) is the guide to the project and local setup; this file records what changed, when it landed, and how it was checked.

- **Merged baseline:** through 22 December 2026 (IST), at [`278123a`](https://github.com/Ishan-113/WiseInvestor/commit/278123a). The baseline combines both contributors' work. Dates come from Git and the dated README notes; earlier entries are deliberately not assigned to either contributor without a reliable record.
- **Daily log:** starting 22 December 2026, record new work under its date and under Ishan or Mayank. Record joint work once under **Shared**. The first entry references the same cutoff rather than duplicating the baseline.

## Merged baseline

| Date (IST) | What landed | Commits |
| --- | --- | --- |
| 28–30 Nov | Django/Flutter foundation; organizations, auth, broker filters, dashboard and responsive UI. | `e04ecb5`, `786ef40`, `946ecca`, `22d769c` |
| 1–4 Dec | Investor trades and recommendations; tenant password recovery, analyst/admin workspaces and publishing permissions. | `88502c1`, `51a1df4`, `a14b5dd`, `c800cb2`, `5553fcb`, `2053e39` |
| 5–8 Dec | Unified themes and navigation; mobile execution, multi-leg strategies and lot/share calculations. | `01de5dd`, `eee4aa4`, `a1c0f87`, `f110b8e`, `1e4d04f`, `afc4224` |
| 9 Dec | Organization-aware login and Information Hub: managed pages, FAQs, announcements and risk disclosures. | `5da2862`, `b5943a4` |
| 10–11 Dec | Multi-broker isolation, equity share units, IST windows and per-user Kite login/sync. | `8d61ea0`, `a21f7dc` |
| 15–18 Dec | Broker adapters, SMTP/OTP handling, Zerodha/Dhan quotes and orders, shared palette and guarded assigned-IP routing. | `a93e4fb`, `3d04705`, `a77b9f3`, `b2eb939`, `20c73e7`, `a61cab0`, `09469a4`, `39fda12` |
| 19 Dec | NSE instrument import; analyst quotes, order preflight/rejection fixes, hosted brokers and guarded AMO handling. | `7b0d024`, `7e81660`, `7b7ef60`, `504fed0`, `8ae917c`, `7808b3e`, `80dc814` |
| 20 Dec | V55 scanner, simulation journals/fills and publishing; responsive analyst UI, validation, guarded Dhan orders and on-demand quotes. | `b8dc3dd`, `2b50449`, `eb5d6b9`, `ce9b646`, `c5a0861` |
| 21 Dec | V55 wallets, settlements, partial exits and costs; quote freshness, broker pilots/setup, order review and frontend polish. | `016db8e`, `5159997`, `6e8ac91`, `70c7cb3`, `0c3aa63`, `33b476c`, `4204949` |
| 22 Dec | V55 moved to Strategies; Kite market-data setup moved to Super Admin; Market/Watchlist hidden without deleting records. | `278123a` |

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

### 24 December 2026 (IST)

#### Mayank (MayankGupta2310)

**Investor onboarding and capital limits**

- First-time order is mandatory subscription selection, verified non-demo broker in the same organization, then the animated strategy questionnaire and dashboard. Django owns and validates the questions, answers, match preview and investor confirmation; first confirmed answers/results persist separately from retakes. No repeat questionnaire for completed users; legacy access and existing positions are preserved. Retakes are in Account & Settings. Multiple answers allowed; questionnaire v3 offers at most two eligible reviewed strategies, and the investor confirms a subset. Only V55 currently qualifies; Options Radar is not eligible for assignment through matching.
- Added a per-investor INR 100,000 cumulative daily new-entry authorization cap across WiseInvestor broker accounts (IST day). Atomic reservations count accepted authorizations, including later rejected/cancelled orders; exits never consume or reset allowance. Existing unresolved entries and higher verified fills are counted. Orders entered outside WiseInvestor are outside this ledger. Fail closed for new entries without a proven capital bound; derivative and short/market orders are not enabled by this change. Admin-only per-strategy quantity limits constrain share/lot quantities alongside published limits. Review and dispatch recheck availability; no live orders tested.
- Redesigned investor onboarding with accessible animated answer cards, progress, match/no-match reveal, reduced-motion support and mobile layouts. Investor Strategies and Signals show independent compact strategy cards and assigned research-only state; removed redundant empty Radar performance placeholders.

**Options Radar: private observation and diagnostic improvements**

- Added the tenant-scoped RadarPaperSession backend journal and local-only importer, durable in the database (recommendations 0010); sanitized aggregate observations, model decisions, costs and simulated outcomes only. Preserved the morning and resumed windows separately when the earlier run was flat and entry-free. No invented observations during the interruption. The analyst page displays last successful scan, observation status, genuine confidence and market view, collapsible scan history (10 events per server page; state retained on auto-refresh), and verified private feed versus disabled customer publication. No raw chain quotes, cash/account data, credentials or private journals are included in Git.
- Dec 24 local session: 73 successful scans, zero qualifying entries/closed trades; 66 at 44% confidence, two at 56%, five at 0%. Fourteen monthly ATM IV failures, one confirmed Kite HTTP 504; initial pre-start failure tracked separately. The old combined volatility reason did not preserve individual gate evidence, so these are legacy observations, not validated profitability or a claim that expiry caused the rejection. Verified NIFTY front maturity 29 Dec and distinct monthly comparison 25 Jan 2027; five calendar days to expiry on Dec 24. New scans retain each gate's actual result and derived IV, expiry, calendar DTE, confidence and direction. No threshold relaxation.
- Corrected the engine and observer to share the 14:30 IST entry cutoff (no late publication or pending entry), analyze throughout the 09:30–15:30 window after the six completed five-minute candle warmup, and retain the 15:10 time-exit rule. Warmup is not a data failure; post-cutoff scans cannot become eligible orders. The selector requires a distinct later monthly maturity; exact monthly ATM quote pair retries once with fresh read-only quotes, never stale or invented IV. Transient GET 500/502/503/504 and connection timeout retries bounded to three attempts; auth/permission/rate errors not retried. Actual 504 is retained and labeled accurately. Importer waits through 15:34 for final observation; trailing recorded errors are preserved. Strategy remains disabled for customer publication; no live orders.
- Added portable local DEBUG-only command `observe_radar_paper --organization <slug> --output-directory <private-directory>` with tenant-scoped existing Kite data session, read-only endpoint allowlist, date-specific files and duplicate-session guard. Use a folder outside Git, and run `sync_radar_paper_report --organization <slug> --day YYYY-MM-DD --summary <summary.json> --log <events.jsonl> --watch` in a second terminal to import. Both use `manage.py` and `--settings=config.settings.dev`. No credentials are transferred; each developer must use their own authorized data connection. Explicit flat interrupted resumes use a separate directory and the importer's prior-file parameters. Production needs approved provider/worker, licensed historical data and separately verified risk controls.
- Historical options research remains exploratory: available free active-contract price/OI histories do not reproduce historical bid/ask/IV or full expired option-chain data. More permissive proxy configurations increased trades but did not hold up under costs/stress; no validated selling model or live enablement. A new real-data private session is needed to verify the corrected diagnostics.

**V55 reliability and resistance research**

- V55 resistance diagnostics now record the actual rejected breakout/entry reference, resistance level, measured room and configured threshold; analyst stock search displays numeric evidence. Separate retrospective KIOCL audit preserves original Dec 24 journal (8.39% opening gain; nearest resistance room 0.16%). No V55 signal-selection, resistance or SMA9 model rules changed; the account-specific entry authorization and quantity guardrails above apply.
- Matched five-year research used 1,233 sealed sessions (22 Dec 2021–21 Dec 2026; 496-stock current-universe archive, not point-in-time). Same baseline 230 trades, net INR 18,975.96 at 0.20% modeled costs / INR 5,473.95 at 0.40%; max DD INR 7,429.51. Nearby-resistance clearance had 299 trades, INR 11,217.28 / -3,479.47. Daily/4H/1H EMA-priority and repeated-rejection variants increased or changed frequency but did not beat V55. The exact resistance-only replacement with unchanged execution and required EMA produced 230 trades, INR -4,623.03 / -13,532.75; without required EMA 375 trades including one unresolved, INR -8,805.22 / -22,740.34. Narrow confluence exception with V55 exits yielded 337 trades, INR 10,669.08 / -5,279.14. No variants deployed. These matched replays are distinct from the published 690-trade archive and are retrospective, not untouched holdouts or guarantees. Reproducible private code and ledgers retained outside Git.

**Verification and handoff**

- Required migrations: executions 0002 and recommendations 0008–0010; back up local DB before migrating and keep all local credentials, sessions, private market-data files and historical journal contents in place.
- Final pre-push check: 29 focused Django tests and 20 focused Flutter tests passed; Django system check and migration dry-run passed with no model changes pending. Coverage included onboarding/persistence/assignment, quantity and daily authorization caps, V55 rejection evidence, independent strategy cards/mobile UI, Radar observer cutoff, expiry separation, timeout handling, per-gate diagnostics, import isolation and analyst authorization. No live orders were sent. Verify your own local session/build/organization after pulling.

**V55 exit review**

- Signals shows confirmed open share quantity and explicit sell stop/limit target reference levels. Neither is submitted automatically; check the broker's existing orders and remaining position before any exit. Kite MIS does not support GTT OCO.
- Offline Kite equity replay converts the original mock pending stop to a target limit instead of submitting a second competing sell order. No change to live order submission, V55 rules or SMA9 alerts; mock fills remain hypothetical.

**Pre-deployment regression**

- Restored native investor startup to the authenticated login gate; the web root remains the institutional enquiries page. Unscoped sign-out returns to login; scoped sign-out still returns to that organization's landing page.
- An already-loaded public announcement opens within its exact selected organization without an unnecessary second organization lookup.
- Fixed narrow dashboard header overflow and kept a visible compact Demo badge. Updated admin regression expectations to verify masking and absence of clear email addresses.
- Pre-open local checks: previous V55 journal complete, eligible analyst, calendar open, risk pauses off, scoped Kite session present before 06:00 IST, enrolled execution-route capability available in the local configuration. These are metadata, not live market or order acceptance proof. Renew the market-data and investor Kite sessions after the daily cutoff.
- Deployment gate: current V55 scheduler and instrument-data session are intentionally loopback development-only. Production requires a separately configured tenant-scoped market-data credential workflow, durable scanner/worker and journal storage, and verified broker egress. Do not enable DEBUG on a public server or claim live scanner/SL/TP readiness from fixture tests. No live order submitted.

- Final overnight verification: 402 Django tests (in-memory SQLite, external network blocked), 370 Flutter tests plus 30 opt-in visual captures, and 4 preview-server tests passed. Flutter static analysis found 0 errors, 3 warnings and 37 lint infos. Django system/migration checks passed. Rebuilt the local frontend and checked HTTP 200 on the tenant landing and backend, with an exact match between served and compiled JS. Previous compiled build retained for rollback. No live broker API call or order was made in those tests.

**Options Radar research integration**

- Reviewed standalone options-strategy-radar archive, without importing config, credentials, sessions, tunnel, or automatic trade engine. Its 442 NIFTY scans included 95 credit candidates but no selling entries; three recorded bull call spreads do not validate the selling model.
- Added independent tenant-scoped strategy definitions, member assignments and versioned scan records (recommendations 0007). V55 signal, entry, exit and accounting code unchanged. New Options Radar starts disabled, with only defined-risk bull put, bear call, iron condor and iron butterfly research candidates. Corrected neutral confidence and removed negative volatile selling confidence; preserved directional PCR/OI/EMA/RSI inputs and modeled expiry EV ranking, with strict timestamp/bid-ask/lot/hedge guards.
- Added organization strategy desk with admin-only assignment and scoped analyst publication; investors receive only assigned, fresh, published research signals via strategy-signals API. Strategies overview and Signals page show the new model without taking over V55. No broker order execution ID or live automatic orders. Account sizing helper fails closed when actual funds or basket margin is missing.
- Explicit normalized-snapshot replay/ingestion interface; provider integration is not enabled. Authorized option-chain feed, historical validation and real margin/position reconciliation are outstanding before live execution. Rules, input schema and operating limitations documented in Backend/apps/recommendations/options_radar/README.md. Focused tests used synthetic fixtures, not live market data.
- Repaired strategy navigation: the analyst strategy directory has independently clickable V55 and Options Radar cards, a scoped per-strategy review page, and return navigation. Admin assignment remains permission-gated; analysts cannot change assignments. The existing V55 workspace and rules remain intact. Initial integration: 32 focused Django and 13 Flutter tests passed. After navigation repair: 17 targeted Django tests passed; local services responded after the backend restart.
- Market session on 24 December: V55 scan completed at 09:30:23 IST, 2,459 scanned, 304 initial quote gaps (106 recovered, 198 stale), no shortlisted stocks or actionable entries. No broker orders. The scan is not proof of broker execution or complete quote coverage.
- Separate private NIFTY research observer and offline replay harness are outside the shared repository; no raw Kite data, session files, personal data, journals, or broker credentials are included. The observer is exploratory, not production or a verified historical backtest. Five offline harness fixture tests passed; licensed multi-year historical options-chain data is still required. Do not publish or redistribute private Kite market data.

### 23 December 2026 (IST)

#### Ishan

- **Merged:** Simplified the tenant portfolio preview by removing the redundant Demo data badge while retaining the illustrative balance and not-actual-performance disclosure. Removed the redundant organization box from tenant sign-in and registration; the URL still fixes the organization and authentication continues to enforce active membership. Seven focused landing/navigation tests passed.
- **Merged:** Mapped organization access denial to the user-facing message "Account does not exist." Added a clear verification-code progress label. A local Gmail OTP delivery took 32 seconds and exceeded the previous 30-second API deadline; development-only password-login and login-code-resend requests now allow at least 60 seconds without automatic resubmission. Other request deadlines, OTP expiration, throttling and tenant permission checks are unchanged. Twenty-four focused mocked authentication tests passed, including a simulated 35-second response. The rebuilt local sign-in URL returned HTTP 200.
- **Deployment follow-up:** The compiled preview measures local browser page load, not deployment/build time. Before sharing partner URLs externally, verify hosted direct-route/reload fallback and the configured public frontend origin, plus tenant isolation across existing sessions. Define a stable public slug policy before distributing permanent links; changing or reusing a slug could break shared onboarding URLs. No new migrations for this changeset.


- **Merged:** Corrected Open Portal links to open the organization's public investor landing page, separately from the admin workspace. Added a compiled Flutter Web loopback preview (`Frontend/run_preview.ps1`) with SPA route fallback for organization deep links and preserved broker callback files. Debug hot reload remains available separately. Removed the temporary startup Navigator so the original tenant path survives asynchronous initialization. On a fresh isolated Chrome preview, the debug build remained on splash after 79 seconds and ~250 requests/32.5 MB; the compiled preview showed the AiNextech page in 16.4 seconds (12 requests/~9.5 MB), with a subsequent institutional page load in 1.3 seconds. Both pages were checked visually; five focused Django, three preview-server and six startup/tenant Flutter tests passed. No broker or trading changes.


- **Merged:** Changed the public root to the institutional enquiry landing page; each active organization has a branded investor link at `/p/<slug>/landing`. The URL determines sign-in, registration and verification scope; the organization name, description, public welcome message/logo and published information retain that scope. Organization admins can copy their investor landing link from their portal. Configure `PUBLIC_FRONTEND_BASE_URL` for deployment and serve SPA routes via an index.html fallback. Legacy direct auth paths are retained for existing bookmarks but not linked from the new platform page. No change to subscription, broker, or trading logic.


- Separated the organization Research Analysts list from general member management. The new analyst-only creation form assigns default role permissions automatically and rejects existing memberships and non-analyst roles. Existing member management and permissions remain available. Verified 35 organization/workflow tests plus the final 5 focused authorization tests; no migrations or live account changes.

- Unified Super Admin and Django Admin creation: the organization code auto-generates when blank, and admin email and initial password are required on create. Existing passwords are never overwritten. Successful organization deletion now also removes exclusive ordinary member accounts that have no other membership or retained history; shared, platform and protected identities are preserved.

- Added the public For Organizations landing page and private Super Admin Organization Enquiries inbox. Validated public write-only intake with rate limiting, no automatic tenant creation, and Super Admin-only review and status updates. Migration 0011 creates the enquiry table; local enquiry records must not be shared in Git.

- Renamed the shared organization Static IP navigation, added the separate Flutter landing page and reference-style footer, and replaced the public guest dashboard entry with verified-account registration. The old guest URL now uses the normal login gate.
- Added the Free signup tier (organization membership migration 0010). Free is not eligible for static IP reservation or requests; the organization portal excludes Free from manual assignment. Free investors can select Silver, Gold or Platinum in the existing no-charge development tier picker. Billing and paid entitlements remain separate; choosing Free does not silently release an existing reserved IP. Existing selections are preserved.


- **Platform information management:** Both public landing pages share one responsive footer. Footer information links explicitly load existing published global records (organization is NULL), independently of the selected tenant. Super Admin > Information Pages reuses the tenant editors for all 11 pages, FAQs, announcements, and risk disclosures with a strict platform-admin guard. Tenant-specific content and drafts remain isolated. No new database tables or migration are needed.
- **Organization landing refinements:** Replaced the demo CTA with Make an enquiry; six feature cards align in equal-height responsive rows (three, two, or one column). The work email remains the applicant contact saved in the private Super Admin Enquiries inbox; submitting does not send email or create an organization.

- Verified new-org creation and sign-in with a missing ORG_ADMIN group through both admin paths. Any local data repair or SQLite backup stays local.

- **Merge verification:** Combined Ishan and Mayank changes; Django system and migration checks passed, 199 Django tests and 69 focused Flutter tests passed using test fixtures. No live orders or email forwarding. Back up each local database before applying pending organizations 0010 and 0011; never copy another developer’s local environment or journals.

#### Mayank (MayankGupta2310)
**Local integration of Ishan's 23 December portal/OTP update (00e4003)**

- Fast-forwarded main from `4493dca` to `00e40031a006ae498df2bf8c6a5c4a08bd7f7679`; all local source changes reapplied without merge conflicts. Retained a recovery stash. No database schema changes during integration or credential/session transfers. Organizations 0010, 0011 and local 0012 were already applied; migration and dry-run checks were clean, so no migration was run.
- Rebuilt the loopback compiled preview with `Frontend/run_preview.ps1` (port 5173, local `PUBLIC_FRONTEND_BASE_URL=http://127.0.0.1:5173`). Restarted Django after checking no pending executions, broker orders, unsettled simulated fills or scan lock. Root, AiNextech landing/login/register, compiled assets and Dhan callback returned HTTP 200. Public API returned the expected tenant and no result for a nonexistent slug. Only AiNextech is active locally; cross-tenant links and admin/public separation were verified with fixtures, not fabricated local organizations. The old debug origin has separate browser storage.
- Verification: 46 Django tests, 138 Flutter tests and 3 preview-server tests passed. Added an existing-session cross-tenant route test, and updated the signup-plan regression test to use the new tenant login route instead of the institutional root; it still verifies retry, correct organization, no payment and onboarding only after a saved tier. Backend checks and `git diff --check` passed. OTP delivery and order behavior used isolated mocks/fixtures, not live email or broker orders.


**Execution and broker workflow** — [53c48e1](https://github.com/Ishan-113/WiseInvestor/commit/53c48e1)

- Zerodha callback uses consistent teal styling and returns focus to the original app tab where supported. Removed accounts may reconnect only within the same user and organization; existing order history remains.
- Fresh V55 signals flow through analyst draft, approval and investor order review. Only the investor's confirmation submits an NSE MIS limit buy; stale, duplicate, cross-workspace or unsupported reviews are blocked.
- Per-account sizing uses available equity cash, 0.5% planned risk, a modeled 0.20% entry-value buffer and an approved share ceiling. Quantity is rounded down; revalidation cannot increase it beyond the confirmed amount.
- Exit alerts use confirmed Kite fills, attributable remaining positions and verified prices or completed 15-minute SMA9 candles. SL/TP and SMA9 alerts are advisory, not attached orders, automatic exits, or background notifications. No live order or exit was tested.

**Opening scanner reliability** — [d195123](https://github.com/Ishan-113/WiseInvestor/commit/d195123)

- Incident: worker started 07:39 IST; the current report was absent by 09:40. The exact stalled stage is unknown; this was not a proved zero-trade day.
- Added bounded waits, 09:25 prior-history prefetch, opening-only candle requests (09:15–09:29:59), cached history reuse, progress sidecars and timing/error diagnostics. A delayed report cannot reopen the 09:40 review window.
- Evidence: original journal had 407 missing/stale quotes out of 2,459 symbols. A separate later read-only reconstruction had 271 gaps, three shortlisted stocks and one simulated entry in 28.7 seconds; it was not a live fill.
- Quote recovery now identifies absent packets, invalid/missing or future timestamps, age over 90 seconds, and malformed price/volume. One targeted retry per failed symbol (up to 600 symbols) uses a 12-second extra budget ending no later than 09:31 IST; late responses are rejected. Valid recovered quotes must pass unchanged screening rules.
- Journals retain initial, recovered and remaining counts, per-symbol reasons, retry status and batch timestamps. The 407 original raw packets were not retained; individual historic causes cannot be reconstructed. Do not invent quotes or backdate signals.

**Server-owned performance and trade history** — [d51c9ec](https://github.com/Ishan-113/WiseInvestor/commit/d51c9ec), [c8d9317](https://github.com/Ishan-113/WiseInvestor/commit/c8d9317)

- The historical SMA9 archive is served by Django, not embedded in Flutter. All 690 original simulated trades remain available in 520 dated reports with symbol, entry/exit and observed times where available, SL, TP, partials, quantity, costs and outcome.
- Archive: 285 wins / 405 losses; 1,195 archive sessions (03 Jan 2022–13 Nov 2026); modeled round-trip cost 0.20%; INR 204,875.13 rounded-row net (INR 204,875.04 unrounded), INR 19,183.45 trade-level max drawdown. In-sample/survivorship-biased; not live results or a promise.
- Kite comparison: 194 completed replay trades, 155 matching date-symbol keys, 535 archive-only and 39 Kite-only; separate clipped periods and one unresolved early exit. It does not independently reproduce the archive.
- Shared schema v1 and atomic, idempotent daily exports keep backtests separate from organization/user/wallet-scoped DB-backed forward simulations and actual non-synthetic broker fills. Missing sessions and export discrepancies are flagged; unknown costs/net stay null. Dhan Trend's 22-row sample is a test fixture only.
- Forward history preserves closing/settlement timestamps and refreshes after settlement, with after-close catch-up. Actual manual/external exits are not inferred from an entry fill. Trade lifecycle shows published, submitted, rejected, partial/full entry fill or cancellation; live realized P&L requires attributable exits.

**Strategies UI and privacy**

- Responsive, compact strategy cards and scaled equity chart leave space for additional models. Daily performance replaces the duplicate ledger and Test details accordion; existing records remain accessible. Fixed INR 100,000 reference view, expandable daily records and shared date filters; removed editable wallet selector and redundant drawdown curve (numeric drawdown retained).
- Both historical and forward-test card bodies select the corresponding view. Indian-rupee grouping and numeric signs are consistent; profitable curves/figures are green, losing red, zero neutral.
- Full shortlist, scanner readiness, progress and per-symbol decisions live in the Research Analyst workspace only. Investor Trade details shows published signals and the signed-in user's lifecycle. The authenticated, organization-scoped operations API redacts unpublished candidate diagnostics for non-analysts.
- Scanner journals and operations reports are backend-owned. The analyst can distinguish shortlisted/entered/rejected/watch states; missing or delayed evidence is not presented as a completed live scan.

**Setup and next-session checks**

- Keep local `.env`, dev DB, session and broker credentials private. Verify organizations migration `0009_static_ip_requests`; back up before any migration. No new migration is required for Mayank’s reporting changes; Ishan’s onboarding/enquiry work adds organizations 0010 and 0011.
- Fresh checkout: run `manage.py check --settings=config.settings.dev`, then `manage.py strategy_performance export --mode backtest --settings=config.settings.dev` to generate the archived daily reports. Forward re-export: `manage.py strategy_performance export --mode forward --date YYYY-MM-DD --all --settings=config.settings.dev`. Operations: `manage.py strategy_performance export-report --date YYYY-MM-DD --settings=config.settings.dev`.
- Default reports live in the server's WiseInvestor/performance storage (override `STRATEGY_PERFORMANCE_ROOT`); historical `backtest/v55_long/daily`, scoped `private/<org>/<user>/<wallet>/forward/v55_long/daily`, and `operations/organizations/<org>/daily` + `operations/private/<org>/<user>/daily`. Scheduler refreshes after 15:30 every five minutes while running; deployed environments need a durable volume and scheduled export command.
- Renew the scoped Super Admin Kite market-data login after 06:00 IST; keep Django running. Check 09:05 readiness, 09:32 report/progress and 09:42 final evidence; do not extend the review window or describe replay as a live fill.
- Verification of the latest changes: Django system check clean, 40 focused backend tests and 14 Flutter tests passed (54 total), including quote recovery, tenant redaction, scanner evidence, card selection, P&L color and mobile/desktop layouts. Both local services responded after restart. No live broker orders were placed; the next market-open run remains unverified.

**Investor and admin workspace improvements**

- Server-rendered custom admin lists now mask email addresses, IPv4/IPv6, proxy hosts and enquiry phone numbers. Raw values are not included in masked cells, tooltips or assignment option labels; scoped row-level Show IP/Show contact is available where operationally needed. Existing authorized detail/edit and account setup flows, permission checks, database values and APIs are unchanged. This is display masking, not database-level DDM or a replacement for authorization.
- Expanded the investor workspace, standalone recommendations, broker holdings/connections, embedded subscription and admin content to fit available desktop width. Recommendations use four columns on large screens, three on standard desktops, two on tablets and one on phones; partial rows preserve column width without fake cards. Authentication/forms and dialogs retain readable widths.
- Added a page-level Show/Hide sensitive data control on masked admin lists. Only authorized platform or organization admins may reveal values already accessible within their scope. Reveal is explicit, not persisted, and the response is private/no-store; individual IP/contact reveal remains row-scoped.
- Recommendation retention: expired recommendations leave the subscriber list and dashboard preview seven days after the earlier published entry deadline or date-only expiry (end of day IST). The filter applies before API pagination and on cached cards. Cancelled/non-expiring records are unchanged. Original recommendation, linked execution, history and analyst/admin access remain intact; no hard delete or migration. Local AiNexTech scan: 14 prior cards, 7 retained, 7 expired beyond retention; one backend and 24 frontend tests passed.
- Investor privacy: masked the assigned execution IP in Account and Connected Brokers, including Upstox/Groww setup copy panels. Signed-in/profile emails and read-only phone displays are masked with individual Show/Hide eye controls. Deliberate Copy IP and authorized edit flows continue to use the original values; no API, credential, routing or database change.
- Refined the recommendations grid: four equal columns where desktop workspace width allows, three on compact desktops, two on tablets and one on mobile. Partial rows preserve their column widths rather than stretching. All 12 recommendation/trading widget tests passed, including sidebar layout, filtered single results and smaller screens.
- Added a separate investor Signals navigation page for current, published V55 live reviews. Strategies keeps the performance and signal overview; Open Signals leads to actionable cards with entry range, stop and target, and the existing account-specific order review. Expired or unavailable reviews have no action; no simulated orders or historical charts on Signals. Existing server-side checks and user confirmation remain unchanged. 36 focused Flutter tests passed.
- Added admin-only server-verified PDF export from Strategy performance (selected mode and applied date range; no private data beyond the signed-in account). Performance displays MM/DD/YY while keeping ISO storage/API dates, and retrieves 20 daily rows per page with full-range summaries. Daily trade records page in 20-row batches (subscriber/broker queries sliced at DB); Recommendations exposes existing API pages with page-local personal filters; organization Static IP inventory and assignment tables use 15-row pages. Compact evidence summary retains backtest limitations and optional Kite details. No trading or schema changes. Verified 7 performance + 15 ledger/IP Django tests and 42 focused Flutter tests.
- Portfolio overview: promoted actual available broker funds to the headline; current holdings value remains a secondary metric and unknown funds stay unavailable rather than zero.
- Added Risk Controls: independent global platform, organization, V55 Long, organization-member and personal entry pauses with reason, explicit resume/confirmation and audit logging. Server checks before new execution and again at queued broker dispatch; new hosted Kite reviews and V55 simulation entries also respect pauses. Cancellation, reconciliation, settlement and scanner remain unchanged. Existing in-flight/external broker orders are not recalled. No live orders tested. Organization migration 0012_trading_pause defaults to no active pauses.
- Moved only the desktop Holdings & Funds link up; connected investor desktops default to compact icon navigation while retaining the user’s explicit expand/collapse preference. My Trades pagination remains a follow-up; the existing development-only dashboard preview had two known failures (mobile overflow and outdated landing expectation), separate from the passing connected-dashboard suite.
- Investor sign-out now clears the session and replaces the authenticated navigation stack with the active organization public landing (`/p/<slug>/landing`), including dashboard menu, confirmed Security sign-out and signup-plan sign-out. Unknown organization falls back to the institutional homepage; explicit cross-organization access still requires sign-out and retains membership checks. 18 focused Flutter tests passed, including the three sign-out paths, returning to login from the landing and removal of protected back navigation. No backend or broker changes.

**Shoonya authentication and AliceBlue local broker pilot**

- Shoonya Step 3: three historical credential attempts mapped to HTTP 502 / BROKER_INTEGRATION_ERROR; upstream emsg was discarded, so the exact historical rejection is unknown. Direct backend egress differed from the member assignment. The verified same-member HTTPS proxy independently returned the assigned public IP. The registered broker primary/backup IP still needs the user to confirm. Personal GenAcsTok now verifies the enrolled same-user/tenant assignment before exchanging the one-time code and all non-order portfolio calls use that scoped transport. The broker-hosted browser sign-in remains separate. Dedicated order route and order approvals are unchanged; no direct fallback or broker order. Recognized upstream IP, checksum and code rejections are categorized without raw errors or credentials. Clear used/failed authorization code on the frontend.
- Added AliceBlue ANT individual OAuth setup (A3 app creation, local redirect, broker-hosted sign-in, one-time authCode / userId verification and documented checkSum exchange). Local-only opt-in for AiNexTech: auth and read-only profile/funds/holdings/positions; no order, modification, cancellation or quote trading support. Available funds represent the broker trading limit; no independent cash ledger claim. Ambiguous holdings and missing position quotes fail rather than fabricating portfolio figures. Read-only endpoints and response mappings use official documentation, not a verified live response. Tutorial subtitles were rate-limited. Production vendor approval is separate. The DB was backed up before applying the local catalog; no schema migration required.
- Local preview access logs omit query strings and callback pages use no-store. Never inspect, share or replay prior raw callback codes. 23 isolated Django tests and four preview-server tests passed; actual broker sign-in is user-controlled. No live trades.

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
