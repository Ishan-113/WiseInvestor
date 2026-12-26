# WiseInvestor legal/accessibility and security readiness — 26 December 2026
Author: MayankGupta2310 (local engineering candidate)

## Scope
This is application-level hardening and technical readiness, not legal certification, penetration-test certification, or a deployed release. No real accounts, credentials, payment, broker orders, publication or production settings were accessed or changed. The legal owner must approve and publish exact tenant-specific text; a link is not compliance.

### Technical changes in the reviewed candidate
- Add exact-tenant, versioned Cookie & Browser Storage Policy and Investor Charter catalog/footer slots; preserve existing CMS content and version history. Unpublished documents remain unavailable. Contextual links on signup and checkout (including checkout reached from Account & Settings); no fallback to an unrelated tenant. No guessed policy text, consent record, registration number, payee, address, or refund schedule.
- Default-only wording: Strategy signals and published signals (not unsupported live claims). Existing tenant custom copy remains untouched. Newly seeded general market/F&O disclosure title avoids claiming official SEBI content; existing version/acceptances not overwritten.
- Use author-provided CMS image alt/semantic labels; decorative repeated tenant logos excluded when equivalent nearby text exists. No blanket WCAG compliance claim.
- Native Django/Super Admin/tenant portal login POST fixed-window limit, default 10/minute for normalized identity + immediate validated REMOTE_ADDR + tenant + named login route. CSRF rejection occurs first; rejection handler redirects same login intentionally without authenticating. Cache keys use keyed hashes, no raw identity or password. Backend cache failure returns 503 fail closed; count all submissions, not just bad credentials; optional peer-only cap off until verified. Ignore X-Forwarded-For for this middleware. Shared ingress/NAT can still contend, short-lived key cardinality and distributed spraying remain. Configure trusted ingress and shared Redis before deploying; route and IP rules require legitimate-load validation.
- Native admin audit records: scoped read-only via established membership permission; no manual add/change/delete/bulk deletion, including superadmin. UserActivityLog is platform-only because event tenant provenance absent. Service writers continue. This is not tamper-proof or immutable database storage.
- Historical CSV/XLSX parser: 8 MiB bounded read, supported .csv/.xlsx only, UTF-8 CSV, 20k data rows, 128 columns, 500k cells, XLSX ZIP max 256 members and 64 MiB declared expansion, no encrypted entries, safe malformed input errors. Existing lazy Excel parser and close behavior retained. Limits configurable in Django settings; review legitimate import volume, upload request ingress caps, XML/parser dependencies, storage quotas and concurrency. Previous oversized/unnamed/unsupported inputs intentionally reject; no existing records deleted.
- New profile image 5 MiB maximum, <=4096px dimensions each, verified image-format handling retained; tests cover JPEG/PNG/GIF rather than a three-format allowlist; no storage relocation, old image deletion or guarantee of malware/metadata stripping.

## 19-point security checklist: observed source, limits and production gates
| Control | Local evidence / status | Before hosted release |
|---|---|---|
| 1. Database row-level security | Application tenant scoping and negative tests; database-native PostgreSQL RLS not implemented/verified. | Verify DB roles/schema and design tenant RLS safely as a distinct migration. |
| 2. API authentication | Explicit roles/public endpoints by design, many regression tests. Not blanket endpoint security certification. | Inventory all routes and deny unauthorized actions; verify actual deployment auth. |
| 3. Never trust frontend | Server-side entitlement, order validation, tenant and risk checks. | Keep API-denial tests and verify allowed flow. |
| 4. IDOR | Scoped queryset/member and foreign-tenant denial checks, audit-admin visibility correction. | Broader independent access matrix and cache/session race validation. |
| 5. Admin protection | Explicit roles, native login rate limit, native audit admin read-only. | Review actual staff roles/MFA/ingress; privileged sessions and operational recovery. |
| 6. Rate limiting | Existing DRF throttles plus separate native-login candidate. | Shared Redis, real reverse proxy trust, request/cardinality limits, NAT behavior. |
| 7. Input validation | ORM/serializer/form validation and bounded import/image candidate. | Fuzz malformed requests, body limits and dependency/resource review. |
| 8. Parameterized queries | ORM use inspected; no blanket claim about all dynamic SQL. | Review any raw SQL and query bindings individually. |
| 9. CORS | Explicit defaults/allowed origins controls. | Exact hosted origins, cross-tenant credentials/cache behavior, no wildcards. |
| 10. HTTPS | Production settings support secure redirect/cookies/HSTS; local fixture only. | Verify certificate, DNS, TLS termination, forwarded scheme and no direct bypass. |
| 11. CAPTCHA | Public enquiries rate limited; CAPTCHA absent. | Decide threat-driven free/approved CAPTCHA or ingress abuse controls; avoid unverified paid services. |
| 12. DEBUG off | Production config disables DEBUG. | Verify actual deployed settings and error page. |
| 13. Security headers | HSTS, secure cookies, nosniff, frame denial in source. CSP absent. | Test report-only CSP for Flutter/CDN then enforce verified compatible policy; check actual headers. |
| 14. Webhook signatures | Razorpay server-side HMAC, account/amount/reference checks and idempotent test paths. | Real merchant keys only after authorization; verify provider setup and webhook lifecycle. |
| 15. Private storage | Synthetic proof retrieval restrictions and tenant checks; actual object/media hosting unverified. | Verify storage ACLs, signed/authenticated download, encryption, retention and backups. |
| 16. File validation | Logo validation, new profile and historical table bounds. | Request limits, safe media serving, parser dependency and resource tests. |
| 17. Admin audit logs | Audit service writers retained; native audit UI read-only and tenant-scoped. | Restricted DB writer access, retention, monitoring and tamper-evidence if required. |
| 18. Dependencies | Existing requirements and Flutter package lock inspected; no proven complete CVE scan. | Run current dependency scans against locked production versions, triage actual findings with free tools. |
| 19. Security review | Independent source review plus synthetic regression; no claim of penetration test. | Authorized staging review and release approval, prioritized remaining blockers. |

## Legal publication gates
Confirm the legal entity, role/registration status, jurisdiction and contact/grievance details, merchant payee, subscription/refund/complaint process, actual data categories/purposes/retention/safeguards and disclosures with owner/counsel. Do not imply SEBI registration or exchange/broker permission without evidence; check applicable RA rules and retail algorithmic requirements, and whether the platform's execution model is permitted. UI/links must not substitute actual published policies or required legally valid consent/KYC. No false reviews or performance promises. DPDP Rules have staged commencement; assess actual effective obligations. Relevant official sources:
- SEBI RA master circular: https://www.sebi.gov.in/legal/master-circulars/feb-2026/master-circular-for-research-analysts_99571.html
- Investor Charter: https://www.sebi.gov.in/legal/circulars/jun-2025/investor-charter-for-research-analysts_94355.html
- Common advertising code: https://www.sebi.gov.in/legal/circulars/dec-2026/common-advertisement-code-for-specified-sebi-regulated-entities_106360.html
- DPDP Rules: https://www.meity.gov.in/static/uploads/2025/11/53450e6e5dc0bfa85ebd78686cadad39.pdf
- Retail algo timeline: https://www.sebi.gov.in/legal/circulars/sep-2025/extension-of-timeline-for-implementation-of-sebi-circular-dated-february-04-2025-on-safer-participation-of-retail-investors-in-algorithmic-trading-_96979.html
- Consumer Protection laws: https://consumeraffairs.gov.in/index.php/pages/consumer-protection-acts
- WCAG 2.2: https://www.w3.org/TR/WCAG22/

## Validation
Exact 27-path combined, independently reviewed overlay passed isolated Django focused checks: 40/40, system check no issues (1 silenced), no migration drift, in-memory SQLite and offline Python network guard. First attempt 39/40 because the existing CSRF failure handler intentionally redirects to the same login (302), not 403. Corrected regression verifies a denied request cannot authenticate/create a session/consume the allowed quota; runtime security code unchanged. Corrected 40/40. Flutter offline focused tests: 14/14 including 5 new policy and image semantics checks and 9 existing onboarding checks. Full combined snapshot gate and browser smoke are pending and must be verified separately. No live data/credentials, actual orders/payments or production claims.


### Full-gate regression repair (test-only)
First full combined snapshot 0cf54ab71096183abd94e491db65a552f628e553a874a222f6f1de55adba1ea9, attempt 36b2918aa222492fa3b063a878756580: Django 736 run, 16 failures, 2 errors, 2 skipped; Flutter 492 pass, 3 fail, 30 skipped; no web build. The fixed-window LocMemCache portal counter survived across independently recreated synthetic fixtures using the same email/peer/tenant, causing 429 and dependent redirects. Do not weaken runtime rate limits. Revised test-only DiscoverRunner isolates only raw portal-login:v1: keys per test in LocMemCache (including overridden CACHES), restores the original method on stopTest, and preserves every unrelated key and configured prefix/version. Actual same-test 429 covered with default and overridden caches; no production throttle/settings alteration. Parallel worker path source-reviewed, not asserted runtime-tested. Separately update stale exact catalog expectations for the two intentional page additions and landing fallback "Strategy signals"; retain custom branding and authorization assertions, extend responsive tenant link tests. Independent source review approved six test-only paths, including two new test/support modules. Corrected isolated affected backend group 83/83 passed, 77.459s; no drift or system issues (1 silenced). Corrected Flutter landing, branding, policy and accessibility group 11/11 passed including mobile/desktop tenant routing; 87s. Full repaired snapshot serial gate and compiled browser smoke still pending; failed snapshot is not release-ready. No live data/orders/payments or push.
