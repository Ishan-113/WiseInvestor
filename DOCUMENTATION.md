# WiseInvestor Development Documentation

Shared datewise development log for **Ishan** and **Mayank** (IST).
See [README](README.md) for setup. The [detailed log before compression](https://github.com/Ishan-113/WiseInvestor/blob/ffdd490cbc9372dc9909e152f7443c9d6a2ff3bb/DOCUMENTATION.md) retains original evidence, commands, test checkpoints and historical notes.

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


The merged baseline ends at `278123a` on 22 December. Earlier work is shared; individual attribution starts below.

## Daily log

### 25-26 December 2026 (IST)

#### Mayank

- Integrated private, organization-scoped **V55 Hybrid** research (original V55 first, Weighted Risky fallback, Compression Breakout). Original V55 and Radar rules retained. Historical reports and authorized data stay local; Hybrid has no investor assignment, publication, live scanner or order execution. Recommendations migrations 0011-0013 create Hybrid and remove temporary WeightedRiskyRun storage.
- Corrected like-for-like simulated costs in private ceiling research: original approximately INR 182,020 over 520 traded days versus Hybrid INR 203,770 over 578 traded days; retrospective archive, modeled fees/slippage and data limitations, not live profit or independent validation. No experimental variant promoted and no existing report silently overwritten. [Hybrid research](docs/V55_HYBRID_CEILING_2026-12-25.md).
- Standardized RA strategy dashboards and report cards; reduced measured RA workload from 401 queries to 3, improved caching and scoped dashboard refresh. The synthetic report export workload improved from 7.152s to 1.808s (3.96x); not a whole-app benchmark. [Performance notes](docs/performance/2026-12-25-optimization.md).
- Hardened tenant and subscription entitlement, revoked staff access, OTP concurrency/deadlines, WebSocket authorization, frontend identity/async state and sensitive log redaction. Strengthened broker generation/callback/sync recovery, durable uncertain-order handling, duplicate prevention, exact daily INR 100,000 turnover and quantity safeguards. Existing exits remain available.
- Hardened scanner candle/quote validation, missing data, session cutoffs, archive prevalidation/deduplication and accounting. Added deterministic invariant fixtures, offline test guard and release fingerprint/check tooling. [Overnight audit](docs/OVERNIGHT_READINESS_2026-12-26.md), [invariant audit](docs/INVARIANT_AUDIT_2026-12-25.md), [release workflow](docs/RELEASE_WORKFLOW.md).
- Recorded free, bounded AI workflows and consent-based content experiments without launching ads, tracking, outreach or paid services. [Prompt pack](docs/AI_WORKFLOW_PROMPTS.md), [content experiments](docs/CONTENT_EXPERIMENTS.md), [reel research](docs/REEL_RESEARCH_LOG.md).
- Seven commits through `027ac43`; Mayank's reported exact-source gate: 608 Django + 465 Flutter + 13 tool tests = 1,086 passed, 31 optional skips, zero failures; local web build and limited bundle signature audit passed. Production-specific checks remain outstanding; no live trades or actual payments. [Full detailed December 25-26 log](https://github.com/Ishan-113/WiseInvestor/blob/027ac43b6e6b4713350c71d3a1aabee99669b135/DOCUMENTATION.md).

#### Ishan

- Replaced blanket Read-Only badges with per-broker readiness labels and account-specific blocker explanations (verified account/static IP, authorization, integration pending, hosted approval, reconnect, or order review available). Account API parsing now requires an explicit true order capability. Eligible Upstox private-pilot/hosted setup uses Connect Upstox; unavailable hosted setup remains gated. 32 focused Flutter tests passed. No order or broker permission changed. Fresh release frontend at port 5173 verified HTTP 200 for both tenant landing pages; backend health also 200.
- Added an offline Groww CASH order contract (regular day limits, stable per-intent references, separate acknowledgment and validated order/trade responses); 18 Groww, AliceBlue, hosted-order and Shoonya fixture tests passed. No transport or broker flags activated. Existing Shoonya/Angel One/Upstox transports are approval-gated, and AliceBlue remains offline. See [broker go-live matrix](docs/brokers/ORDER_READINESS_2026-12-26.md).
- Fixed tenant loading-screen logo: fetch the exact current public organization branding without caching; use a neutral name-only loading state when no logo exists. The platform root retains its own mark. Local preview HTML updated without recompiling Dart; 4 startup and 4 preview tests passed, with live tenant API and PNG checks. Deployment with a cross-origin API should set `wiseinvestor-api-base` in `web/index.html` to the same API URL used by Flutter. Verified local preview.
- Fast-forwarded local main from `ffdd490` to `027ac43`, retaining the condensed earlier documentation and Mayank's full historical evidence in the pinned upstream log. No source conflicts or push.
- Backed up local SQLite with integrity and foreign-key checks; applied recommendations 0011-0013. Django check and migration drift passed; no pending migration. Local focused offline backend tests: 27 passed; Flutter: 68 passed (one non-fatal widget tap warning). No live orders or actual payments. Full 1,086-test gate is Mayank's reported result, not rerun locally.


### 24 December 2026 (IST)

#### Ishan

- Made tenant accounts independent: same email can register in separate organizations with separate passwords, OTPs, memberships and plans. Tenant sessions expire after 24 hours; sign-out clears only that tenant and Create account opens registration.
- Made enquiry fields mandatory and added status/reject/reopen/delete (unlinked only) and prefilled Create Organization actions.
- Added tenant landing customization for logo, text, cards, footer and palette; fixed logo removal, loading branding, sidebar links and published tenant-only Customer Reviews.
- Added Free default (no static IP or Strategies/Signals), paid pricing ₹500/₹1,000/₹1,500, tier upgrades, payment register and idempotent IP allocation. Ordinary recommendations remain governed by their own visibility rules.
- Built tenant-branded payment summary, separate simulated gateway with UPI/Card/Net banking and sample-only details, and hosted Razorpay checkout scaffolding with signed webhooks, reconciliation and payment history. Merchant keys/settlement remain unconfigured; see [gateway handoff](docs/payments/GATEWAY_HANDOFF.md).
- Improved local OTP responsiveness with bounded background delivery and on-demand instrument search; 10,000-instrument fixture initial recommendation response fell from 7.094s to 0.116s.
- Standardized broker setup for existing/new eligible tenants (including AliceBlue); added guarded member-assigned IP enrollment before Shoonya token exchange and private loopback-only personal Upstox OAuth pilot. Catalog setup is not live-order authorization. Zerodha/Dhan require verified account and route; AliceBlue/Groww remain read-only, other order gates remain enforced. See [broker handoff](docs/brokers/LOCAL_DEV_HANDOFF.md).
- Integrated Mayank's `a83110b` and `43d0200` changes, preserving existing work; merged/pushed `85ba8d2` and `765002d`. Locally removed two RMB investor test accounts after authorized backup; this deletion is not shared and must not be repeated by Mayank.
- Applied migrations after verified local backup: organizations 0013–0015, accounts 0004–0005, payments 0002–0003, executions 0002, recommendations 0007–0010. Accounts identity migration is not safely reversible after duplicate tenant emails exist.
- Verification: 489 Django tests before reviews work, then 33 Django and 26 Flutter focused tests; full final rerun interrupted. Earlier focused checkpoints and timings are in the detailed log. No actual payment or live order.
- Fast-forwarded to Mayank's `ffdd490`, with no conflicts. Paid onboarding and strategy retake reflect Mayank's latest update below. Condensed this log without changing implementation; all 9 focused Flutter onboarding and strategy-retake tests passed locally.

#### Mayank

- Integrated independent Options Radar research desk: tenant assignments, analyst review, defined-risk spreads, freshness/liquidity/margin guards, and investor research signals. Disabled by default; licensed options history/feed and validation are still needed. [Radar README](Backend/apps/recommendations/options_radar/README.md).
- Added private Radar observer/import journal, per-gate rejection evidence, bounded GET retries, paginated scan history and 14:30 entry cutoff (analysis until 15:30). Dec 24 observation: 73 scans, zero qualifying entries; no customer publication.
- Preserved original V55 rules; added exact resistance evidence and confirmed open quantity/SMA9 exit reference levels. Resistance variants failed to outperform the baseline; none deployed. Historical replays do not establish live performance.
- Added per-investor ₹1 lakh daily cumulative new-entry authorization cap and admin strategy quantity limits; recheck at review/dispatch, keep exits available.
- Restored native sign-in, tenant announcement scope, responsive layout and privacy-safe callbacks. Shoonya read-only requests use verified scoped egress; added AliceBlue individual OAuth/portfolio pilot.
- Integrated Ishan's `85ba8d2` and `765002d`; migration and integrity checks passed, local data preserved.
- Latest `ffdd490`: restored first-time paid flow **payment → verified same-tenant non-demo broker → server-backed questionnaire → dashboard**; pending paid members resume without paying again. Free setup remains optional; completed/legacy paid users retain access. Restored tenant-scoped strategy retake in Account & Settings.
- Release QA: 490 Django, 402 Flutter (before final retake fix), 30 visual, 4 preview and 6 callback cases passed; 28 final affected tests passed. Builds, 94 templates and 167 static files checked. Nonfatal analyzer/OpenAPI warnings remain. See [release QA and deployment checklist](docs/RELEASE_QA_2026-12-24.md). No real payments or orders tested.

### 23 December 2026 (IST)

#### Ishan

- Added institutional landing and tenant-specific investor portals (`/p/<slug>/landing`); removed redundant organization selectors from sign-in/register, preserved URL scope and corrected Open Portal links.
- Added compiled web preview and deep-link fallback; fresh fixture browser startup improved from over 79s to 16.4s. Improved OTP timeout/error wording and login progress.
- Added Free plan (no IP), organization enquiry inbox, public footer and Super Admin information editors; removed guest preview. Enquiries save privately, not email automatically.
- Aligned organization creation/password forms, restored default admin permissions, separated Research Analysts from member management and cleaned up exclusive orphan accounts on authorized tenant deletion.
- Renamed Static IP navigation; unified local Shoonya/Angel One/Groww and other broker setup across existing/new tenants. Upstox approved hosted app still required; no live capabilities enabled merely by catalog changes.
- Integrated `ebb0d3e` and retained privacy/risk tests. Applied organizations 0010–0012 after backup; verification included 250 Django and 142 Flutter distinct focused cases across reruns. My Trades pagination remained open.

#### Mayank

- Improved Zerodha callback/reconnect, V55 fresh analyst review and investor-confirmed MIS entry sizing (0.5% risk, 0.20% modeled buffer, approved share ceiling); confirmed-fill exit alerts are advisory, not automated SL/TP.
- Fixed scanner bounded waits, opening history prefetch, stale/missing quote retry and diagnostics. Keep 09:30–09:40 review window; later reconstruction is not a live trade.
- Moved performance/history to server-owned daily reports: 690 original simulated trades, separate scoped forward wallets and real broker fills. Kite replay did not reproduce historical results. [V55 setup](docs/v55-paper-automation.md).
- Improved strategy cards, performance/equity curve, privacy masking/reveal, responsive grids and available funds headline; added Signals, seven-day expired recommendation retention, admin-only PDF export and pagination.
- Added multi-scope entry kill switches (organizations 0012); cancellations/reconciliation remain available, in-flight orders are not recalled.
- Added scoped Shoonya token/portfolio routing and AliceBlue read-only OAuth pilot; exact historical Shoonya HTTP 502 cause unconfirmed. Callback query data excluded from preview logs.
- Verified Ishan's tenant portal handoff and regression fixtures; 46 Django, 138 Flutter and 3 preview tests passed for that integration. No live order.

### 22 December 2026 (IST)

#### Shared

- Established the merged baseline at `278123a` and shared datewise documentation.

#### Ishan

- Refined navigation, workspace title, IST Django admin display, broker setup full pages/numbered steps, Mock connection and removal of disconnected accounts while retaining history.
- Fixed recommendation/strategy navigation, stale async results, category validation and last-known paper fills. Moved V55 to Strategies and Kite data connection to Super Admin; removed Market/Watchlist from investor navigation.
- Added automatic paper scan, analyst review queue, isolated ₹20,000 simulation replay and individual hosted Kite review; no automatic live submission or protection. [V55 paper setup](docs/v55-paper-automation.md).
- Added password+OTP login, recoverable unverified signup, tier selection and tenant IP allocation/request alerts (organizations 0007–0009); initial guest preview later superseded by Free registration.
- Focused Django/Flutter tests passed; no real broker orders.

#### Mayank

- Added scoped read-only Upstox registered-IP checks, callback metadata and setup guidance for Upstox, Angel One and Shoonya (`336a158`). Seven Django and 21 Flutter tests passed.

## Current handoff and outstanding work

- Keep local `.env`, SQLite, credentials, sessions, private data and V55 journals outside Git. Use your own authorized broker/data accounts; back up before migrations. [Local handoff](docs/brokers/LOCAL_DEV_HANDOFF.md).
- Use current [release QA checklist](docs/RELEASE_QA_2026-12-24.md) for deployment, HTTPS, OTP, worker, backup and callback checks. No public DEBUG or dummy QA deployment.
- Razorpay merchant onboarding, public signed HTTPS webhooks and real settlement verification remain pending. Demo checkout is not a real payment; recurring billing/refunds are separate.
- V55 market-data login is separate from trading: renew after 06:00 IST before weekday scan 09:15–09:30; review before 09:40. Deploy supervised production workers with proper calendar/data rights and durable journals before promising live scans. Paper simulation and approved user-confirmed broker review are distinct; no automatic live exits.
- Broker/catalog readiness, verified assigned IP, broker authorization and actual fills are different milestones. Use approved provider onboarding; never bypass restrictions or enable trading merely with a catalog flag. Radar stays research-only/disabled.
- Earlier logs and fixture test results are historical, not verification of the current checkout. See [20 Dec bug log](docs/bug-log-2026-12-20.md), [21 Dec review](LOCAL_REVIEW_2026-12-21.md) and [broker comparison](docs/brokers/BROKER_SETUP_COMPARISON.md).

## How to add an update

Add the latest IST date at the top of **Daily log**, then short bullets under **Ishan**, **Mayank** or **Shared**. Record changes, commit, verification and outstanding work; link detailed reports instead of copying them. Mark local/unmerged work clearly. Never include private data or credentials.
