# WiseInvestor Backend

Django 5.2 + Django REST Framework multi-tenant backend powering WiseInvestor's REST APIs, Channels WebSockets, and server-rendered Super Admin, Tenant Organization, Researcher Workbench, and Public Information portals.

> For full cross-repository architecture, Flutter client integration, and multi-tenant workflows, see the root [`../README.md`](../README.md).

---

## Directory Structure

```text
WiseInvestor/
├── Backend/                        # Django 5.2 backend API, ASGI & server-rendered portals
│   ├── apps/                       # 19 domain & platform Django apps
│   ├── common/                     # Shared permissions, pagination, middleware, exceptions, crypto
│   ├── config/                     # Settings (base/dev/test/prod), root URLs, ASGI/WSGI, Celery
│   ├── integrations/               # Pluggable broker, marketdata & payment adapters (Mock active)
│   ├── static/                     # Shared CSS & JS assets served via STATICFILES_DIRS & WhiteNoise
│   ├── templates/                  # Django HTML templates (superadmin, organization, information, auth, admin)
│   ├── .env.example                # Environment variable template
│   ├── requirements.txt            # Python dependencies
│   └── manage.py                   # Django CLI entrypoint
└── Frontend/                       # Flutter User application
```

---

## Tech Stack (`Backend/requirements.txt`)

- **Core:** Django `>=5.2,<5.3`, Django REST Framework `>=3.15,<4.0`, `django-filter`, `django-cors-headers`, `django-environ`
- **Database:** SQLite (`db.sqlite3` default for local development via `DB_ENGINE=sqlite3`) or PostgreSQL via `psycopg[binary]` (`DB_ENGINE=postgresql` or `DATABASE_URL`)
- **Auth & Security:** `djangorestframework-simplejwt` (`HS256` JWT + refresh rotation & blacklisting), Google OAuth2 (`google-auth`), `cryptography` (MultiFernet envelope encryption)
- **Async & Realtime:** Celery `>=5.4,<6.0` + `django-celery-beat` (database scheduler), Redis (`redis`), Django Channels `>=4.2,<5.0` + `channels-redis`, `uvicorn[standard]`
- **API Docs & Serving:** `drf-spectacular` (OpenAPI 3, Swagger UI, ReDoc), `gunicorn`, `whitenoise`, `openpyxl`, `Pillow`
- **Portal UI & Static Assets:** Bootstrap `5.3.3` + custom portal stylesheets under `Backend/static/css/` (`theme.css`, `layout.css`, `tables.css`, `dashboard.css`, `components.css`, `information.css`, `authentication.css`, `recommendation_form.css`) and scripts under `Backend/static/js/` (`main.js`, `charts.js`, `workbench.js`)

---

## Backend Apps (`Backend/config/settings/base.py`)

| App | Responsibility |
| --- | --- |
| `apps.accounts` | Custom email-based `User` model (`AUTH_USER_MODEL = "accounts.User"`), `Role`, `UserRole`, OTP auth, password reset, Google OAuth2, JWT refresh & logout, theme preference |
| `apps.organizations` | Multi-tenant `Organization` (`code`, `slug`, `is_platform_org`), `OrganizationMembership`, `superadmin_urls.py`, `org_portal_urls.py`, `information_views.py`, `researcher_views.py`, `workbench_views.py`, `TenantAdminMixin` |
| `apps.users` | `UserProfile` (personal & risk profile), `/api/v1/users/profile/`, and org-scoped admin user listing/activation endpoints |
| `apps.brokers` | Tenant-scoped `Broker`, encrypted `UserBrokerAccount`, `BrokerAuthSession`, and cascading Organization/Admin filters in Django Admin |
| `apps.instruments` | Tenant-scoped `Exchange` and tradable `Instrument` masters |
| `apps.marketdata` | Indices, market quotes, candles, watchlists, and price alerts |
| `apps.recommendations` | Multi-leg recommendations, lifecycle transitions, immutable `RecommendationHistory`, deterministic `analysis_engine.py`, bulk CSV/XLSX import, and `/api/v1/admin/` aggregation |
| `apps.executions` | Assisted multi-leg order execution, validation, and broker reconciliation (`AUTOMATED_EXECUTION_ENABLED=False` by default) |
| `apps.orders` | `BrokerOrder`, fills, events, and Channels WebSocket `OrderUpdatesConsumer` (`/ws/orders/`) |
| `apps.portfolio` | Holdings, positions, portfolio snapshots, and P&L synchronization |
| `apps.analytics` | Portfolio & platform analytics overview |
| `apps.subscriptions` | Tenant-scoped `SubscriptionPlan`, `UserSubscription`, and `user_has_entitlement()` checks |
| `apps.payments` | `Payment` records, idempotent `PaymentWebhookEvent`, and `MockPaymentGatewayAdapter` (`MOCK_PAY`) |
| `apps.notifications` | In-app notifications and user notification preferences |
| `apps.research` | Tenant-scoped `ResearchArticle` publishing (with entitlement checks for `PREMIUM`) |
| `apps.reports` | Performance reporting endpoints |
| `apps.audit` | Tenant-scoped `AdminAuditLog` entries |
| `apps.configuration` | Tenant-scoped `SystemSetting` and versioned `RiskDisclosure` + `UserRiskDisclosureAcceptance` |
| `apps.information` | Organization-scoped 11-page catalog (`InformationPage`), `InformationFAQ`, `PublicAnnouncement`, rich-text to `content_blocks` editor (`editor.py`), public web (`/information/`) and API (`/api/v1/information/`) |

> **Integration Adapters (`Backend/integrations/`):** Currently `BrokerAdapterFactory` registers only `"MOCK"` (`MockBrokerAdapter`), `get_market_data_provider()` returns `MockMarketDataProvider` (`MOCK_FEED`), and `PaymentGatewayFactory` supports the legacy local `MOCK_PAY` adapter. Paid signup and upgrade checkout use the separate Razorpay hosted Payment Links adapter; see [gateway handover](../docs/payments/GATEWAY_HANDOFF.md).

---

## Authentication, JWT, OTP, CORS & RBAC

### Roles (`apps.accounts.models.Role.RoleName`)
- **Choices:** `SUPER_ADMIN`, `ORG_ADMIN`, `ORG_MEMBER`, `ADMIN`, `RESEARCH_ANALYST`, `SUPPORT`, `USER`.
- **Global Roles vs. Organization Membership:** Global roles (`UserRole` / `User.is_superuser`) and organization-scoped roles (`OrganizationMembership.role`) are strictly separated. Public self-registration grants global `USER` and creates an active `ORG_MEMBER` membership in the validated selected organization.

### JWT, OTP & Throttling (`Backend/config/settings/base.py`)
- **JWT (`SIMPLE_JWT`):** `HS256`, `15` minute access lifetime (`JWT_ACCESS_TOKEN_LIFETIME_MINUTES`), `7` day refresh lifetime (`JWT_REFRESH_TOKEN_LIFETIME_DAYS`), `ROTATE_REFRESH_TOKENS=True`, `BLACKLIST_AFTER_ROTATION=True`.
- **OTP Policy:** `OTP_LENGTH=6`, `OTP_EXPIRY_SECONDS=300`, `OTP_MAX_ATTEMPTS=5`, `OTP_RESEND_COOLDOWN_SECONDS=60`.
- **DRF Throttle Rates:** `anon` (`60/min`), `user` (`300/min`), `auth_login` (`10/min`), `auth_register` (`10/min`), `otp_request` (`5/min`), `otp_verify` (`10/min`), `auth_google` (`20/min`), `order_execute` (`30/min`).
- **CORS Headers:** `django-cors-headers` is placed first in `MIDDLEWARE`; `CORS_ALLOW_HEADERS` explicitly allows `x-organization-id`, `x-organization-slug`, `x-request-id`, `idempotency-key`, `authorization`, and standard headers. In `config.settings.dev`, `CORS_ALLOW_ALL_ORIGINS=True` and localhost/127.0.0.1 origin regexes are enabled by default.

### Auth Endpoints (`/api/v1/auth/`)
| Endpoint | View | Purpose |
| --- | --- | --- |
| `POST /api/v1/auth/register/` | `RegisterView` | Register user in selected organization & dispatch OTP |
| `POST /api/v1/auth/verify-otp/` | `VerifyOTPView` | Verify registration OTP & issue JWT tokens |
| `POST /api/v1/auth/resend-otp/` | `ResendOTPView` | Resend OTP (cooldown-enforced) |
| `POST /api/v1/auth/login/` | `LoginView` | Email/password starts an email-code challenge; tokens are issued by POST /api/v1/auth/login-otp/verify/ |
| `POST /api/v1/auth/login-otp/request/` | `LoginOTPRequestView` | Request passwordless login OTP |
| `POST /api/v1/auth/login-otp/verify/` | `LoginOTPVerifyView` | Verify login OTP & issue JWT tokens |
| `POST /api/v1/auth/google/` | `GoogleAuthView` | Google OAuth2 ID-token login |
| `POST /api/v1/auth/token/refresh/` | `CustomTokenRefreshView` | Refresh & rotate JWT tokens |
| `POST /api/v1/auth/logout/` | `LogoutView` | Blacklist refresh token |
| `POST /api/v1/auth/password-reset/request/` | `PasswordResetRequestView` | Request password reset OTP |
| `POST /api/v1/auth/password-reset/confirm/` | `PasswordResetConfirmView` | Confirm OTP & set new password |
| `GET /api/v1/auth/me/` | `MeView` | Current authenticated user details |
| `POST /api/v1/auth/change-password/` | `ChangePasswordView` | Change password for authenticated user |
| `GET /api/v1/auth/roles/` | `RoleListView` | List platform roles |
| `POST /api/v1/auth/roles/assign/` | `UserRoleAssignView` | Assign role to user |
| `POST /api/v1/auth/roles/revoke/` | `UserRoleRevokeView` | Revoke role from user |

---

## Web Portals & Route Map (`Backend/config/urls.py`)

### Server-Rendered Web Routes
- `/` (`RootEntryView`) → Redirects authenticated valid superadmins to `/superadmin/`, otherwise redirects to `/superadmin/login/`
- `/superadmin/` (`apps.organizations.superadmin_urls`) → Platform Super Admin login/logout, dashboard, organization management, members, users, brokers, instruments, subscriptions, recommendations, research, audit logs, and settings
- `/o/<slug:organization_slug>/` (`apps.organizations.org_portal_urls`) → Tenant Organization Portal:
  - Landing, login/logout, forgot-password, password setup
  - Dashboard (`/o/<slug>/dashboard/`), members, users, brokers, instruments, subscriptions, research, reports, roles/permissions, settings, audit logs
  - Researcher Workspace (`/o/<slug>/workspace/`), workbench analysis/payoff/AI-assist endpoints, and recommendation CRUD/transitions/history
  - Organization Information Management (`/o/<slug>/information/`) — 11-page catalog with rich-text editor, FAQs, announcements, and risk disclosures
  - Tenant Analyst Directory (`/o/<slug>/analysts/`)
- `/information/` (`apps.information.web_urls`) → Public organization-scoped Information Hub (pages, FAQs, announcements, risk disclosure)
- `/analysts/` (`PublicPlatformAnalystDirectoryView`) → Public Platform Analyst Directory
- `/preferences/theme/` (`UserThemePreferenceView`) → Theme preference endpoint
- `/django-admin/` (`/admin/` redirects here) → Tenant-scoped Django Admin Console (`TenantAdminMixin`)
- `/api/docs/`, `/api/redoc/`, `/api/schema/` → OpenAPI 3 documentation

### REST API & WebSocket Map
- `GET /api/v1/health/` — Liveness/readiness & database connectivity check
- `/api/v1/auth/` — Authentication, OTP, JWT, OAuth2, roles (`apps.accounts.urls`)
- `/api/v1/organizations/` — Public list (`GET ""`), `GET my/`, `POST <org_id>/set-default/` (`apps.organizations.urls`)
- `/api/v1/users/` — `GET/PUT/PATCH profile/` (`apps.users.urls`)
- `/api/v1/brokers/` — Broker catalog, connect/callback, accounts & funds (`apps.brokers.urls`)
- `/api/v1/instruments/` — Exchanges & instruments (`apps.instruments.urls`)
- `/api/v1/market/` — Market indices, quotes, candles, watchlists & alerts (`apps.marketdata.urls`)
- `/api/v1/recommendations/` — Trade recommendations (`apps.recommendations.urls`)
- `/api/v1/executions/` — Execution batches & reconciliation (`apps.executions.urls`)
- `/api/v1/orders/` — Broker order listing, detail & cancellation (`apps.orders.urls`)
- `/api/v1/portfolio/` — Portfolio summary, holdings, positions & sync (`apps.portfolio.urls`)
- `/api/v1/analytics/` — Portfolio analytics overview (`apps.analytics.urls`)
- `/api/v1/subscriptions/` — Subscription plans, status & mock subscribe (`apps.subscriptions.urls`)
- `/api/v1/payments/` — Payment webhook endpoint (`apps.payments.urls`)
- `/api/v1/notifications/` — Notifications & preferences (`apps.notifications.urls`)
- `/api/v1/research/` — Research articles (`apps.research.urls`)
- `/api/v1/reports/` — Performance reports (`apps.reports.urls`)
- `/api/v1/config/` — Risk disclosures & user acceptances (`apps.configuration.urls`)
- `/api/v1/information/` — Public organization-scoped pages, FAQs, announcements & risk disclosures (`apps.information.api_urls`)
- `/api/v1/admin/` — Admin & Analyst APIs (`apps.recommendations.admin_urls`)
- `/ws/orders/` — Django Channels WebSocket order updates (`config/asgi.py` -> `OrderUpdatesConsumer`)

---

## Local Setup & Commands (PowerShell, from the repository root)

1. **Configure Environment:** Copy `Backend/.env.example` to `Backend/.env` only if it does not already exist. For a disposable local walkthrough, use `config.settings.dev`, a new SQLite database, `USE_REDIS=False`, `CELERY_TASK_ALWAYS_EAGER=True`, `OTP_USE_DJANGO_CACHE=True`, and explicit `EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend` rather than the example's Gmail SMTP placeholders. Generate unique local-only signing and Fernet keys, set `V55_AUTO_SCAN_ENABLED=False`, `FEATURE_AUTOMATED_EXECUTION_ENABLED=False`, `MOCK_BROKER_ENABLED=True` and `PAYMENT_CHECKOUT_MODE=DISABLED`, and leave live broker credentials unset. Use a synthetic recipient and read its OTP privately from the local server console. Configure real SMTP separately only for authorized environments.
2. **Create/Use Virtual Environment & Install Dependencies:**
   ```powershell
   cd Backend
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
3. **Run Migrations & Seed the AiNextech Organization:** Verify the effective database is the new disposable local database first; seeding writes data.
   ```powershell
   .\.venv\Scripts\python.exe manage.py migrate
   .\.venv\Scripts\python.exe manage.py seed_sample_organization
   ```
   The command keeps the `SUPERADMIN` platform organization and defaults to the AiNextech tenant (`--name AiNextech --code 1`). It no longer creates the WiseInvestor demo tenant or a hard-coded demo admin. Register and verify a synthetic investor through normal OTP on the new local database before treating the walkthrough as usable.
   Optional helper to attach an existing user to an active non-platform organization:
   ```powershell
   .\.venv\Scripts\python.exe manage.py associate_user_organization --email user@example.com --organization <org-slug> --dry-run
   ```
4. **Collect Static Assets & Start Server:**
   ```powershell
   .\.venv\Scripts\python.exe manage.py collectstatic --noinput
   .\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
   ```
   *(For ASGI WebSocket support `/ws/orders/`, run `.\.venv\Scripts\uvicorn.exe config.asgi:application --host 127.0.0.1 --port 8000`.)*
5. **Run Checks & Tests:**
   ```powershell
   .\.venv\Scripts\python.exe manage.py check --settings=config.settings.test
   .\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run --settings=config.settings.test
   .\.venv\Scripts\python.exe manage.py test --settings=config.settings.test
   ```

   For a single-startup equivalent of the three checks, run `.\.venv\Scripts\python.exe check_all.py`. Optional test labels narrow only the test stage. Bare `manage.py test` defaults to the isolated test settings unless explicitly overridden; runserver and other management commands retain the development default.

### Zerodha Instrument Master Sync

- Set the app-wide `ZERODHA_API_KEY` and `ZERODHA_API_SECRET` in `Backend/.env`.
- Register `https://<your-domain>/api/v1/brokers/callback/relay/` as the Kite Connect redirect URL and set the same URL as `ZERODHA_REDIRECT_URL`.
- A Platform Super Admin opens `/superadmin/instruments/`, selects **Connect Zerodha**, completes the daily Kite login, then selects **Sync instruments**. The access token is encrypted in the database and is never sent to the frontend.
- The sync updates canonical instruments and Zerodha-specific broker mappings in one transaction. It can also be run after authorization with:
  ```powershell
  .\.venv\Scripts\python.exe manage.py sync_zerodha_instruments
  ```
- Kite access tokens expire daily; the Super Admin must log in again before the next sync. Failed downloads or invalid CSV do not replace the existing instrument data.

## Signup plan selection

New email signups record a pending plan choice on their organization membership.
The app resumes this step after email verification or a later sign-in. Send
`tier` (`SILVER`, `GOLD`, or `PLATINUM`) and `organization_slug` to
`POST /api/v1/subscriptions/signup-plan/` as the signed-in member. Repeating the
same selection is safe. Eligible existing investor memberships without a saved tier are prompted once as well. Staff, saved choices, and active subscriptions are preserved.
This captures a tier and completes onboarding only; it does not create a payment
or grant a paid entitlement.

## Static IP requests after signup

Tier selection can reserve an unused active execution IP from the investor's
organization. Account calls `GET /api/v1/organizations/execution-ip/` and submits a
request with `POST` to the same endpoint when no IP is assigned. Include the
selected organization in `X-Organization-Slug`. No proxy configuration is
returned. Pending requests stay visible in the organization portal until an
admin assigns an IP. Back up your local database before applying the workflow
migrations. Broker allowlisting, proxy credentials and live order testing remain
separate from allocation.
