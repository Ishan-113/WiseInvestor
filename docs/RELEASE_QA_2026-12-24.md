# WiseInvestor handoff QA - 24 December 2026 (IST)

**Owner:** Mayank (MayankGupta2310)
**Base:** `765002d4e5c605fc7781b838e00631988b77feba` with local onboarding and Account & Settings fixes. Ready for the deployment owner's refinement and staging checks; not a certification of live trading or live payment readiness.

## Confirmed fixes and merge audit

- Restored paid onboarding: subscription checkout, verified same-tenant non-demo broker, server-backed strategy questionnaire, then dashboard. Returning paid members resume at their pending step without another payment; completed/legacy members and Free access remain intact.
- Restored the previously unrendered paid investor strategy-retake card in Account & Settings, on mobile and desktop. It loads the saved backend match, opens the questionnaire, saves only after server confirmation, reloads the displayed match, and binds the request to the displayed tenant. Free users never load this restricted card. Initial confirmed answers remain in the database independently of retakes.
- Reviewed the handoff diff against Mayank's `43d0200`: no tracked source files were deleted. Original V55 engine, rules, scheduler and historical ledger, Options Radar engine and observer, daily entry cap, order execution and kill-switch implementation were unchanged by the shared merges. Strategy endpoint entitlement changes intentionally restrict Free/Pending access. Reviewed replaced test assertions (tenant identity, review publishing, mask/reveal, paid checkout), not just the number of tests.
- No real account data reset, broker orders, payments, reviews or credentials created by QA. The working checkout has local changes only; no push performed.

## Recorded checks

| Check | Result |
| --- | --- |
| Full Django suite (in-memory SQLite; outbound connections blocked) | 490 passed, 0 failed |
| Full Flutter suite after restoring paid onboarding, before retake-card fix | 402 passed, 0 failed; 30 visual cases intentionally run separately |
| Flutter desktop/tablet/mobile dark/light visual cases | 30 passed; 54 fixture screenshots |
| Local SPA preview and broker callback scripts | 4 Python + 6 JavaScript passed |
| Final retake-card regression and affected Account / Subscription tests | 28 passed, including 4 new cases at 390px and 1280px; full suite not repeated after this isolated UI fix |
| Django templates | 94/94 compiled |
| Django check, migrate --check, makemigrations --check --dry-run | Passed; no pending migration/drift |
| Synthetic production settings checks | 0 Django errors, 0 security warnings; 72 OpenAPI schema warnings (12 W001, 60 W002). Strict warning-free deploy gate is not clean. |
| Flutter analyzer before retake fix | 0 errors, 23 warnings and 74 infos; unused retake widget subsequently fixed. Other lint warnings remain; this is not a warning-free analysis. |
| Production static collection | 167 files in isolated output |
| Final local web build | Compiled in 74.7s; served JS hash prefix `9fa8d654555337ce` verified |
| Final synthetic production web build | Compiled in 90.2s with explicit dummy API URL; hash prefix `c8e9bc9925761c85`. Not served or deployed. |

Full suites and visual/callback checks cover tenant-scoped login/OTP/session isolation, Free/paid checkout and idempotency, broker setup and callbacks, backend questionnaire persistence, strategy assignment, recommendation creation/publishing/expiry, Signals, portfolio/funds, trade review, risk pause, order safeguards, V55 journals/performance/exit and quote-recovery fixtures, Radar research, masked privacy, Information pages, branding, role-scoped PDF/export and responsive layout. Counts are test cases, not live trades or real-world performance evidence. After the final localized card fix, all 28 affected tests were rerun. Local HTTP read-only smoke checked public portal routes, backend health, protected admin/analyst pages and unauthenticated API denials, and verified the served preview matches its compiled artifact. Synthetic fixture screenshots are not customer portfolio data.

## Deployment-owner checklist (before enabling real money)

1. Use the actual HTTPS frontend and API origins; build Flutter with `APP_ENV=production` and explicit `API_BASE_URL`; configure `PUBLIC_FRONTEND_BASE_URL`, `DJANGO_ALLOWED_HOSTS`, CORS and CSRF origins. Configure SPA fallback for the tenant routes while preserving physical callback assets. Do not deploy the dummy QA build or development preview server.
2. Provision production PostgreSQL, Redis, workers and scheduler, HTTPS/proxy settings, secret storage, static/media serving and backups. Apply migrations to the target database after backup; verify restore and tenant isolation. Do not copy Mayank's or Ishan's local SQLite, private journals, `.env`, credentials or sessions.
3. Verify real OTP delivery and expiration, branded sign-in/signup, password recovery, subscription and portal access on staging. Paid first-time onboarding requires a usable authorized broker for that tenant; without one, it intentionally cannot complete. Test the real authorization and approved assigned-IP route with the account owner before any live trading. Do not treat a successful fixture or card label as proof of broker acceptance.
4. Keep Razorpay disabled or in expressly configured test mode until the authorized merchant completes eligibility, account settlement and signed HTTPS webhook/reconciliation verification. No real merchant credentials were configured here. Test duplicate and mismatched captures and tenant binding before accepting money.
5. Keep live automatic execution disabled. The V55 automatic scheduler is a development-runserver feature: deploy a properly supervised production worker and a verified exchange calendar/data source before promising live scans. V55 signals and assisted order reviews do not constitute proof of real fills; entry risk caps apply separately and the account holder must confirm orders. Intraday Kite stop and target reference levels are not an automatically linked live OCO. Verify exit handling, rejection, idempotency and emergency pause on approved staging/sandbox workflows before real trading. Options Radar remains private research, not a published or validated trade service.
6. Review public claims, market-data rights, genuine consented reviews and applicable approvals with the deployment owner before publishing strategy results or offering customer trading. Historical and modeled results must be labeled accurately. Resolve the API documentation warnings if the release requires complete OpenAPI contracts.

**Local preview:** `http://127.0.0.1:5173/p/ainextech/landing`
**Local backend:** `http://127.0.0.1:8000/superadmin/`
