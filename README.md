# Intuvane

Intuvane is a **multi-tenant investment advisory and trade-recommendation platform** built with a **Django REST Framework backend** (`Backend/`) and a **Flutter client application** (`Frontend/`). It enables advisory organizations to publish structured research and trade recommendations while end investors browse recommendations, track their portfolio, connect broker accounts via backend-mediated adapters, and confirm trade executions explicitly.

> **Documentation Scope & Verification:** This README reflects the current repository source code as the source of truth and explicitly distinguishes implemented capabilities from simulated/mocked adapters and planned features.

**Development history:** [Shared documentation by date and contributor](DOCUMENTATION.md).

**Release workflow:** [Builder, independent reviewer, benchmark and approval gate](docs/RELEASE_WORKFLOW.md).

**Pulling onto another machine?** Start with the [local developer handoff](docs/brokers/LOCAL_DEV_HANDOFF.md). It covers one-time per-organization broker setup, fixed localhost ports, callbacks, and offline tests. A Git pull does not migrate your database or copy any broker accounts or credentials.

---

## Table of Contents

1. [Project Introduction](#1-project-introduction)
2. [Core Capabilities](#2-core-capabilities)
3. [Technology Stack](#3-technology-stack)
4. [System Architecture](#4-system-architecture)
5. [Repository Structure](#5-repository-structure)
6. [Backend Architecture](#6-backend-architecture)
7. [Flutter Architecture](#7-flutter-architecture)
8. [Multi-Tenant Architecture and Authorization](#8-multi-tenant-architecture-and-authorization)
9. [Authentication and User Onboarding](#9-authentication-and-user-onboarding)
10. [Recommendation and Research Workflow](#10-recommendation-and-research-workflow)
11. [Information Hub and Organization Portal](#11-information-hub-and-organization-portal)
12. [API Overview](#12-api-overview)
13. [Local Development Setup](#13-local-development-setup)
14. [Environment Configuration](#14-environment-configuration)
15. [Testing and Quality Checks](#15-testing-and-quality-checks)
16. [Graphify and AI-Assisted Development](#16-graphify-and-ai-assisted-development)
17. [Security and Development Guidelines](#17-security-and-development-guidelines)
18. [Current Implementation Status / Roadmap](#18-current-implementation-status--roadmap)
19. [Contribution Workflow](#19-contribution-workflow)
20. [Documentation References](#20-documentation-references)

---

## 1. Project Introduction

### What Intuvane Is
Intuvane is a multi-tenant platform separating **advisory research publishing** from **investor trade execution**. Multiple independent advisory organizations operate on a shared platform while maintaining strict tenant boundaries for members, analysts, instruments, recommendations, disclosures, public information pages, and audit logs.

### Problem It Solves
- **Multi-tenant advisory isolation:** Advisory organizations need dedicated spaces to manage research analysts, compliance pages, risk disclosures, and trade calls without exposing drafts or tenant records across organizations.
- **Controlled recommendation lifecycle:** Research analysts require structured authoring tools and multi-leg strategy tracking with an explicit approval gate before ideas reach investors.
- **User-confirmed execution boundary:** Investors need visibility into live recommendations and portfolio context without giving the platform automatic, unconfirmed trade execution authority (`AUTOMATED_EXECUTION_ENABLED` defaults to `False`).
- **Centralized broker credential security:** Broker tokens and adapters stay on the backend using envelope encryption (`common/utilities.py`), rather than embedding broker secrets inside client apps.

### Intended Users
| Persona | Primary Interface | Role Scope |
| --- | --- | --- |
| **Platform Super Admin** | Super Admin Portal (`/superadmin/`), Django Admin (`/django-admin/`) | Platform-wide management across organizations |
| **Organization Admin** | Organization Portal (`/o/<slug>/`), Admin API (`/api/v1/admin/`), scoped Django Admin | Manages a single organization's members, analysts, settings, information, and publishes recommendations |
| **Research Analyst** | Researcher Workspace (`/o/<slug>/workspace/`), Admin/Analyst API | Authors, edits, analyzes, and submits recommendations for review within assigned organizations |
| **Support Staff** | Scoped Organization Portal / Admin views (permission-gated) | Organization-scoped support visibility |
| **End Investor (`ORG_MEMBER` / `USER`)** | Flutter User App (`Frontend/`), Public Information Hub (`/information/`) | Browses published recommendations and portfolio details, and executes confirmed orders |

---

## 2. Core Capabilities

| Capability | Status | Verified Details |
| --- | --- | --- |
| **Organization-aware user access & tenant isolation** | Implemented | `Organization` and `OrganizationMembership` enforce tenant boundaries; requests propagate context via `X-Organization-Slug` / `X-Organization-ID` headers (`Backend/apps/organizations/context.py`). |
| **Authentication & account management** | Implemented | Email/password registration, OTP email verification, password followed by email OTP login, JWT access/refresh with token rotation and blacklisting, password reset, profile CRUD, and theme preferences. Google OAuth2 ID-token login (`POST /api/v1/auth/google/`) is implemented on backend and in Flutter `AuthService`/`AuthApiService`. |
| **Multi-portal administration** | Implemented | Server-rendered Super Admin Portal (`/superadmin/`), tenant Organization Portal (`/o/<slug>/`), public Analyst Directory (`/analysts/`, `/o/<slug>/analysts/`), and scoped Django Admin (`/django-admin/`). |
| **Research Analyst workspace & recommendation lifecycle** | Implemented | Deterministic analysis/payoff/suggestion workbench (`Backend/apps/recommendations/analysis_engine.py`, `workbench_views.py`), multi-leg authoring, version history snapshots (`RecommendationHistory`), CSV/XLSX bulk historical import, and `DRAFT -> REVIEW -> PUBLISHED -> ACTIVE/PAUSED/CLOSED/CANCELLED` governance. |
| **FREE / PREMIUM / PLAN visibility & entitlement** | Backend & API Implemented; Frontend Checkout Placeholder | Backend enforces `user_has_entitlement()` on recommendation detail (`RecommendationDetailView`), execution (`initiate_execution`), and premium research (`ResearchArticleDetailView`). Flutter shows entitlement lock/preview state, while `SubscriptionScreen` (`Frontend/lib/apps/user/account/screens/subscription_screen.dart`) is currently a "Coming Soon" placeholder. |
| **User Dashboard, Recommendations & Account** | Implemented | Flutter User App (`UserDashboardScaffold`) connects to Django APIs via `ApiClient` for dashboard snapshots, recommendations, orders, portfolio, notifications, and profile. Local suggestion accept/reject decisions persist in `SharedPreferences` (`LocalSuggestionDecisionRepository`). |
| **Information Hub & Organization Portal CMS** | Implemented | Organization-scoped 11-page catalog, FAQs, announcements, and immutable risk disclosures managed in `/o/<slug>/information/` with a rich-text editor (`Backend/apps/information/editor.py`) and consumed publicly via `/information/`, `/api/v1/information/`, and Flutter `InformationHubScreen`. |
| **Brokers, Market Data, Orders, Executions & Portfolio** | Mock workflows and broker-specific adapters / local pilots | Confirmed-order workflow, portfolio sync and broker catalog are implemented. Broker capabilities, sessions, tenant configuration and IP routing all affect readiness. See the [local handoff](docs/brokers/LOCAL_DEV_HANDOFF.md) for per-broker setup and verification limits. |
| **Payments & Subscriptions** | Sandbox / Mock Only | Backend includes `SubscriptionPlan`, `UserSubscription`, `Payment`, `PaymentWebhookEvent`, and `MockPaymentGatewayAdapter` (`MOCK_PAY`). Live payment gateway adapters and Flutter checkout flows are not yet implemented. |

---

## 3. Technology Stack

### Backend (`Backend/requirements.txt`)
- **Language & Runtime:** Python (`3.12.10` verified in local `.venv`), Django `>=5.2,<5.3`
- **API & Validation:** Django REST Framework `>=3.15,<4.0`, `django-filter`, `django-cors-headers`, `django-environ`, `drf-spectacular` (OpenAPI 3, Swagger UI, ReDoc)
- **Authentication & Security:** `djangorestframework-simplejwt` (`HS256` JWT + refresh rotation and token blacklisting), `google-auth`, `cryptography` (MultiFernet envelope encryption)
- **Database:** SQLite (`db.sqlite3` default for local development) and PostgreSQL (`psycopg[binary]`)
- **Async, Realtime & Scheduling:** Celery `>=5.4,<6.0`, `django-celery-beat`, Redis (`redis`, `channels-redis`), Django Channels `>=4.2,<5.0`, `uvicorn[standard]`
- **Media, Imports & Serving:** `Pillow`, `openpyxl` (bulk historical recommendation import), `gunicorn`, `whitenoise`
- **Server-Rendered Portals UI:** Django Templates, Bootstrap `5.3.3` / custom glassmorphism CSS (`Backend/static/`), Chart.js (where used in portal views)
- **Testing:** Django test runner (`manage.py test`), `pytest`, `pytest-django`, `factory-boy`

### Frontend (`Frontend/pubspec.yaml`)
- **Framework & Language:** Flutter (`3.50.1` verified, stable channel), Dart SDK `^3.14.0`
- **Core Packages:**
  - `material_ui: ^1.1.0`
  - `http: ^1.2.0`
  - `flutter_secure_storage: ^9.2.2`
  - `shared_preferences: ^2.5.6`
  - `url_launcher: ^6.3.2`
  - `cupertino_icons: ^1.0.8`
- **Testing & Linting:** `flutter_test`, `flutter_lints: ^6.0.0`, `Frontend/analysis_options.yaml`

---

## 4. System Architecture

WiseInvestor follows a three-surface client/server architecture centered on a modular Django backend:

```text
Flutter User App  <-->  Django REST API (/api/v1/) & WebSockets (/ws/orders/)  <-->  Database / Redis / Celery / Mock Adapters
Web Portals       <-->  Django Server-Rendered Views (/superadmin/, /o/<slug>/, /information/, /django-admin/)
```

```mermaid
flowchart LR
    subgraph Clients
        Flutter["Flutter User App (Frontend/lib/user_main.dart)"]
        Browser["Admin / Analyst / Public Browser (Portals)"]
    end

    subgraph Backend["Django Backend (Backend/)"]
        CORS["CORS and RequestCorrelation Middleware"]
        DRF["DRF API (/api/v1/*, JWT + Org Headers)"]
        WS["Channels ASGI (/ws/orders/, OrderUpdatesConsumer)"]
        Portals["Server-Rendered Portals (/superadmin/, /o/slug/, /information/)"]
        Services["Domain Apps and Services (accounts, organizations, recommendations, information, executions, marketdata, portfolio)"]
        Adapters["Integration Adapters (MockBrokerAdapter, MockMarketDataProvider, MockPaymentGatewayAdapter)"]
    end

    subgraph Infra["Persistence and Async Workers"]
        DB[("SQLite (dev) / PostgreSQL (prod)")]
        Cache[("LocMemCache (dev) / Redis (cache, Channels, Celery)")]
        Celery["Celery Worker and Beat (eager in dev when USE_REDIS=False)"]
        SMTP["SMTP Email Backend (OTP and setup links)"]
    end

    Flutter -->|HTTPS/JSON + Bearer JWT + Org Headers| CORS
    Flutter -.->|WebSocket /ws/orders/| WS
    Browser -->|Session Cookie + CSRF| Portals
    CORS --> DRF --> Services
    Portals --> Services
    WS --> Services
    Services --> DB
    Services --> Cache
    Services --> Celery
    Services --> Adapters
    Celery --> SMTP
```

### Key Architectural Responsibilities
- **Frontend (`Frontend/`):** Manages user authentication, token persistence (`SecureStorageService`), automatic 401 refresh (`ApiClient`), active organization selection (`OrganizationContextController`), UI rendering across mobile/desktop/web breakpoints, and explicit two-step trade confirmation before invoking execution APIs.
- **Backend (`Backend/`):** Owns all business rules, tenant isolation, RBAC permission enforcement, OTP generation/hashing, Fernet envelope encryption of broker tokens, recommendation lifecycle and versioning, public information validation, and audit logging.
- **Organization Context Propagation:** The Flutter `OrganizationContextController` tracks the selected `OrganizationSummary`. During registration, OTP verification, login, and authenticated requests, `X-Organization-Slug` (and/or `X-Organization-ID`) headers and/or request fields carry the selected tenant to the backend, which validates membership server-side.
- **CORS & Correlation:** `django-cors-headers` is placed first in `MIDDLEWARE` (`Backend/config/settings/base.py`) and permits `x-organization-id`, `x-organization-slug`, `x-request-id`, `idempotency-key`, `authorization`, and standard headers. `RequestCorrelationMiddleware` attaches `X-Request-ID` to responses and log records.

---

## 5. Repository Structure

```text
WiseInvestor/
├── Backend/                                # Django 5.2 backend, REST API & web portals
│   ├── apps/                               # 19 domain & platform Django apps
│   │   ├── accounts/                       # Custom User, Role, UserRole, OTP, JWT, OAuth2
│   │   ├── organizations/                  # Organization, OrganizationMembership, portals, workbench
│   │   ├── information/                    # Public pages, FAQs, announcements, rich-text editor
│   │   ├── recommendations/                # Multi-leg recommendations, lifecycle, history, analysis engine
│   │   ├── research/                       # Research articles & attachments
│   │   ├── brokers/                        # Broker catalog & encrypted UserBrokerAccount
│   │   ├── instruments/                    # Exchanges & tradable Instrument master
│   │   ├── marketdata/                     # Indices, quotes, candles, watchlists, price alerts
│   │   ├── executions/                     # Multi-leg execution engine & reconciliation
│   │   ├── orders/                         # BrokerOrder, fills, events, WebSocket consumer
│   │   ├── portfolio/                      # Holdings, positions, snapshots, P&L sync
│   │   ├── subscriptions/                  # Plans, user subscriptions & entitlement checks
│   │   ├── payments/                       # Payment records & idempotent webhook events
│   │   ├── notifications/                  # Notifications & user preferences
│   │   ├── analytics/                      # Portfolio/platform analytics overview
│   │   ├── reports/                        # Performance report endpoints
│   │   ├── users/                          # UserProfile & org-scoped admin user endpoints
│   │   ├── configuration/                  # SystemSetting, RiskDisclosure & user acceptances
│   │   └── audit/                          # Tenant-scoped AdminAuditLog
│   ├── common/                             # Permissions, pagination, middleware, exception & crypto utils
│   ├── config/                             # Settings (base/dev/test/prod), root URLs, ASGI/WSGI, Celery
│   ├── integrations/                       # Pluggable broker, marketdata & payment adapters (Mock active)
│   ├── templates/                          # HTML templates (base, components, superadmin, organization, information, auth)
│   ├── static/                             # Shared CSS/JS assets for server-rendered portals
│   ├── .env.example                        # Environment configuration template
│   ├── requirements.txt                    # Python dependencies
│   ├── manage.py                           # Django CLI entrypoint
│   └── README.md                           # Backend-focused notes
├── Frontend/                               # Flutter client application & widget library
│   ├── lib/
│   │   ├── main.dart                       # Default entry point (delegates to user_main.dart)
│   │   ├── user_main.dart                  # Production/configurable User App entry point
│   │   ├── component_gallery_main.dart     # Dev entry point for shared component showcase
│   │   ├── user_dashboard_preview_main.dart# Offline/demo dashboard preview using mock repositories
│   │   ├── core/                           # Config, network ApiClient, secure storage, auth, org context
│   │   ├── apps/user/                      # User App features (dashboard, recommendations, trading, portfolio, information, account)
│   │   └── shared/                         # Design system tokens/themes, reusable components, auth forms
│   ├── test/                               # Unit, widget, auth, repository, and visual regression tests
│   ├── web/                                # Flutter Web shell & manifest
│   ├── android/                            # Android Gradle wrapper & manifest
│   ├── pubspec.yaml                        # Dart/Flutter dependencies
│   ├── analysis_options.yaml               # Static analysis rules
│   └── README.md                           # Default Flutter starter README
├── .agents/                                # AI/Graphify workspace rules, skills & workflows
│   ├── rules/graphify.md
│   ├── skills/graphify/
│   └── workflows/graphify.md
├── .gitignore
└── README.md                               # Root project documentation (this file)
```

---

## 6. Backend Architecture

### Project Layout & Settings Split
Django configuration lives in `Backend/config/`:
- `Backend/config/settings/base.py` — Shared apps, middleware, DRF, SimpleJWT, Spectacular OpenAPI, CORS/CSRF, Celery, logging, and OTP policies.
- `Backend/config/settings/dev.py` — Local development overrides (`DEBUG=True`, `10.0.2.2` host support for Android emulator, optional in-memory cache/Channels + eager Celery when `USE_REDIS=False`, console email fallback when SMTP credentials are absent, and `SessionAuthentication` alongside `JWTAuthentication` for browsable API testing).
- `Backend/config/settings/prod.py` — Strict production validation requiring non-insecure `DJANGO_SECRET_KEY`, `ENCRYPTION_MASTER_KEY`, `DJANGO_ALLOWED_HOSTS`, HTTPS/HSTS headers, and restricting OpenAPI docs to `IsAdminRole`.
- `Backend/config/settings/test.py` — Isolated in-memory SQLite (`:memory:`), `LocMemCache`, `InMemoryChannelLayer`, eager Celery, `locmem` email, and fast `MD5PasswordHasher`.

### Application Layers
Each domain app inside `Backend/apps/` follows a clean separation:
- `models.py` — Relational schema, constraints, and domain state invariants.
- `services.py` — Atomic business transactions (`@transaction.atomic`), lifecycle transitions, audit logging, and integrations.
- `serializers.py` — DRF payload validation and representation.
- `views.py` (and `*_views.py`) — Thin DRF `APIView` classes or Django template `View` classes delegating business logic to services/queries.
- `urls.py` (`api_urls.py`, `web_urls.py`, `org_portal_urls.py`, `superadmin_urls.py`, `admin_urls.py`) — Explicit route mapping.
- `common/permissions.py` — Reusable DRF permissions (`IsVerifiedUser`, `IsPlatformSuperAdmin`, `IsAdminRole`, `IsResearchAnalyst`, `IsSupportRole`, `IsAdminOrResearchAnalyst`, `IsAdminOrSupport`, `IsOwnerOrAdmin`, etc.).

### API Conventions & Health / Docs Endpoints
- **API Base Path:** `/api/v1/`
- **Success Envelope (`common/utilities.py#success_response`):**
  ```json
  {
    "success": true,
    "message": "Optional status message",
    "data": {},
    "meta": {},
    "request_id": "..."
  }
  ```
- **Pagination Envelope (`common/pagination.py#StandardPageNumberPagination`):** Returns `success`, `count`, `total_pages`, `current_page`, `next`, `previous`, and `results` (default `page_size = 20`, `max_page_size = 100`). Append-only streams can use `StandardCursorPagination`.
- **Error Envelope (`common/exceptions.py#custom_exception_handler`):**
  ```json
  {
    "success": false,
    "error": {
      "code": "ERROR_CODE",
      "message": "Human-readable error summary",
      "details": {},
      "request_id": "..."
    }
  }
  ```
- **Health & API Schema Endpoints:**
  - `GET /api/v1/health/` — Liveness/readiness check verifying database connectivity (`200 healthy` or `503 degraded`).
  - `GET /api/schema/` — OpenAPI 3 schema (`drf-spectacular`).
  - `GET /api/docs/` — Swagger UI.
  - `GET /api/redoc/` — ReDoc UI.

---

## 7. Flutter Architecture

### Entry Points
| Entry Point | Purpose |
| --- | --- |
| `Frontend/lib/main.dart` | Default entry point; delegates immediately to `user_main.dart`. |
| `Frontend/lib/user_main.dart` | Main User App entry point initializing `AppBootstrap(flavor: AppFlavor.user)` and `UserApp`. |
| `Frontend/lib/user_dashboard_preview_main.dart` | Development-only preview launching `UserDashboardScaffold` with deterministic mock repositories (`MockUserDashboardRepository`, etc.) and no running backend required. |
| `Frontend/lib/component_gallery_main.dart` | Development-only entry point showcasing shared design-system widgets (`ComponentGalleryScreen`). |

> **Note:** `AppFlavor` defines both `user` and `admin` enum values in `Frontend/lib/core/config/app_environment.dart`, and `AppConfig` configures flavor titles, but only the **User App** (`Frontend/lib/apps/user/`) is currently implemented in Flutter. Administrative workflows live in the backend Django portals (`/superadmin/` and `/o/<slug>/`).

### Bootstrap, Routing & Gates
- **Bootstrap (`Frontend/lib/core/services/app_bootstrap.dart`):** Instantiates `AppConfig`, `SecureStorageService`, `AuthService`, `ApiClient`, `AuthApiService`, `OrganizationApiService`, and `OrganizationContextController`, and restores any persisted session (`authService.restoreSession()`).
- **Theme & Root (`Frontend/lib/apps/user/app/user_app.dart`):** Syncs organization context from authenticated sessions, loads persisted light/dark mode via `ThemeController`, and wires `UserRouter`.
- **Routing & Guards (`Frontend/lib/apps/user/navigation/user_router.dart`, `user_routes.dart`):**
  - Authenticated routes wrap `AuthGate` -> `SignupPlanGate` -> optional `BrokerOnboardingGate` -> `UserHomeScreen` (`UserDashboardScaffold`). Paid subscribers go directly to the workspace after verified checkout. Connect brokers and complete strategy preferences later in Account; broker-dependent backend authorization checks still apply.
  - Public routes expose `/login`, `/login/otp`, `/register`, `/register/verify`, `/password-recovery`, and all `/information/*` routes (accessible both pre-login and post-login).
- **Networking (`Frontend/lib/core/network/api_client.dart`):** Injects `Accept: application/json`, `Content-Type: application/json`, `Authorization: Bearer <token>`, optional `X-Organization-Slug` / `X-Organization-ID` headers, and handles transparent single-flight token refresh on `401` errors using `sessionGeneration` guards.

### Feature Modules (`Frontend/lib/apps/user/`) & Shared UI (`Frontend/lib/shared/`)
- **Features:** `account/`, `dashboard/`, `information/`, `notifications/`, `portfolio/`, `recommendations/`, `screens/`, `shared/`, `trading/`

**V55 scan and analyst review:** See [V55 paper automation setup and verification](docs/v55-paper-automation.md) for local auto-start, review-only previews, and the separate ₹20,000 simulation.

**V55 paper trading:** Open **Strategies** below **Recommendations** in the analyst portal or investor app. Platform admins manage the local quote and V55 session for each organization under **Super Admin > Kite Connect**. This is separate from Instrument Master sync and investor broker login; local credentials, sessions and paper journals are not shared through Git.
- **Shared Design System:** `Frontend/lib/shared/themes/` (`app_colors.dart`, `app_typography.dart`, `app_spacing.dart`, `app_semantic_colors.dart`, `app_theme_foundation.dart`, `theme_controller.dart`) and `Frontend/lib/shared/components/` (buttons, cards, forms, inputs, tables, feedback banners, responsive layout helpers).

---

## 8. Multi-Tenant Architecture and Authorization

WiseInvestor uses a strict multi-tenant hierarchy:

**Platform Super Admin -> Organizations -> Organization Members**

### Tenant Boundary & Membership Model
- **Tenant Entity (`Backend/apps/organizations/models.py#Organization`):** Stores `name`, `slug`, `code`, `contact_email`, `description`, `is_active`, `is_platform_org`, and `settings`.
- **Membership Link (`OrganizationMembership`):** Connects `User` and `Organization` with a scoped `role` (`accounts.Role`), `is_active`, `is_default`, and `invited_by`, enforcing uniqueness per `(organization, user)` (`uq_org_membership_org_user`). A single user can belong to multiple organizations with different roles in each.

### Global Roles vs. Organization-Scoped Roles
- **Global Roles (`accounts.UserRole` + `User.is_superuser`):** Defined on `Role.RoleName` (`SUPER_ADMIN`, `ORG_ADMIN`, `ORG_MEMBER`, `ADMIN`, `RESEARCH_ANALYST`, `SUPPORT`, `USER`). Public self-registration grants only the global `USER` role.
- **Organization-Scoped Roles (`OrganizationMembership.role`):** Determines what a user can do inside a specific organization (`ORG_ADMIN` / `ADMIN`, `RESEARCH_ANALYST`, `SUPPORT`, `ORG_MEMBER` / `USER`).
- **Strict Separation:**
  - Holding a global `USER` role does **not** create organization membership (`OrganizationMembership` is required).
  - An **Organization Admin** (`ORG_ADMIN` / `ADMIN` inside an organization) manages *only* their assigned organization(s) and **never** has platform-wide cross-tenant authority.
  - Only a **Platform Super Admin** (`is_superuser=True` or global `SUPER_ADMIN` role via `is_platform_super_admin`) can inspect and administer across all organizations.

### Role Responsibilities
| Role | Scope | Capabilities & Restrictions |
| --- | --- | --- |
| **Platform Super Admin** | Platform-wide | Creates/activates/deletes organizations, manages platform users, inspects cross-tenant resources via `/superadmin/` and `/django-admin/`. |
| **Organization Admin (`ORG_ADMIN`)** | Assigned org(s) | Manages org profile, members/analysts, roles/permissions, settings, instruments/brokers view, Information Hub pages/FAQs/announcements/disclosures, and reviews/approves & publishes recommendations. Cannot create recommendations via API (`AdminRecommendationListCreateView` restricts creation to Research Analysts or Platform Super Admin). |
| **Research Analyst (`RESEARCH_ANALYST`)** | Assigned org(s) | Accesses Researcher Workspace (`/o/<slug>/workspace/`), analysis/payoff/AI-assist workbench, creates/edits own draft recommendations, and submits drafts to `REVIEW`. Cannot directly approve/publish their own recommendations (`OrganizationRecommendationTransitionView` enforces approver status). |
| **Support (`SUPPORT`)** | Assigned org(s) | Scoped read/support permissions within assigned organization(s). |
| **Organization Member (`ORG_MEMBER`)** | Assigned org(s) | Standard investor account; accesses published recommendations (subject to visibility/entitlement), portfolio, orders, and public org information. |

### How Isolation & Permissions Are Enforced
- **Organization Context Resolution (`Backend/apps/organizations/context.py#resolve_request_organization`):** Resolves `request.organization` from `X-Organization-ID` / `X-Organization-Slug` headers or query/body parameters, verifies organization existence/active status, and verifies active membership for non-super-admins (falling back to the user's default active membership when allowed).
- **DRF APIs (`Backend/common/permissions.py` & domain views):** Combine authentication/verification (`IsVerifiedUser`) with role checks (`HasRole`, `IsAdminOrResearchAnalyst`, `IsPlatformSuperAdmin`) and organization queryset filtering.
- **Django Admin (`Backend/apps/organizations/admin_mixins.py#TenantAdminMixin`):** Automatically scopes querysets, foreign-key choices, and permission checks in `/django-admin/` to organizations where the staff user holds an active `ORG_ADMIN` / `ADMIN` membership (or full access for Platform Super Admin).
- **Organization Portal (`Backend/apps/organizations/portal_utils.py#OrganizationPortalMixin`):** Validates the URL `<organization_slug>`, ensures the logged-in verified user holds an active membership (and required Django model permissions / org role) for that specific tenant, and logs administrative actions to `AdminAuditLog`.

---

## 9. Authentication and User Onboarding

### Complete Registration, OTP, and Login Flow
1. **Organization Selection (`Frontend/lib/shared/authentication/organization_selector_field.dart`):**
   - On Registration, Password Login, and OTP Login screens, users load active non-platform organizations from `GET /api/v1/organizations/` via `OrganizationContextController`.
2. **Registration (`POST /api/v1/auth/register/`):**
   - Frontend sends `first_name`, `last_name`, `email`, `password` (and optional `mobile`) plus the selected organization context (`X-Organization-Slug` / `X-Organization-ID` header and organization identifier).
   - Backend (`Backend/apps/accounts/services.py`) atomically creates an inactive, unverified `User`, assigns the global `USER` role, creates an active `OrganizationMembership` with `ORG_MEMBER` for the validated non-platform organization, generates a 6-digit OTP stored as an HMAC-SHA256 digest (`Backend/apps/accounts/otp.py`), and dispatches the email asynchronously via Celery (`send_otp_email_task`) after transaction commit.
   - Public registration can never create `ADMIN`, `ORG_ADMIN`, `RESEARCH_ANALYST`, `SUPPORT`, or `SUPER_ADMIN` privileges.
3. **OTP Verification (`POST /api/v1/auth/verify-otp/`):**
   - Validates the OTP within expiry/attempt limits (`OTP_EXPIRY_SECONDS=300`, `OTP_MAX_ATTEMPTS=5`), activates and verifies the user, re-ensures `USER` role and `ORG_MEMBER` membership for the selected organization, and issues a SimpleJWT `access` + `refresh` token pair along with user & organization context.
   - Resend is rate-limited via `POST /api/v1/auth/resend-otp/` (`OTP_RESEND_COOLDOWN_SECONDS=60`).
4. **Login (`POST /api/v1/auth/login/` followed by the email OTP challenge verification):**
   - Validates credentials or OTP, verifies active membership in the requested organization (`_validate_user_organization_membership`), and returns JWT tokens + active organization metadata.
   - Tokens are stored in `FlutterSecureStorage` (`SecureStorageService`). `ApiClient` automatically refreshes access tokens via `POST /api/v1/auth/token/refresh/` (which rotates refresh tokens and blacklists used ones) and logs out via `POST /api/v1/auth/logout/`.
5. **Password Recovery:**
   - Implemented via `POST /api/v1/auth/password-reset/request/` and `POST /api/v1/auth/password-reset/confirm/`, wired in Flutter's `UserPasswordRecoveryScreen`.
6. **Optional Broker Onboarding (`BrokerOnboardingGate` & `BrokerOnboardingScreen`):**
   - After login, `BrokerOnboardingGate` checks `authService.session.needsOnboarding`.
   - Users can optionally connect a supported broker account or click **"I'll do this later"** / **"Continue to Dashboard"** (persisting `broker_onboarding_skipped_<userKey>` in `SharedPreferences`) to enter the dashboard immediately without a broker link.

---

## 10. Recommendation and Research Workflow

### Step-by-Step Lifecycle
1. **Authoring & Workbench (`ResearcherWorkspaceView`, `OrganizationRecommendationCreateView`):**
   - Inside `/o/<slug>/workspace/`, a Research Analyst selects an instrument category (`EQUITY`, `INDEX`, `FUTURES`, `OPTIONS`), exchange, and instrument from the tenant-scoped `Instrument` master.
   - The Intelligent Workbench (`Backend/apps/organizations/workbench_views.py` + `Backend/apps/recommendations/analysis_engine.py`) provides deterministic technical indicator analysis (SMA, EMA, RSI, MACD, trend/volatility signals), rule-based trade suggestions, multi-leg payoff curve calculations, and structured data-grounded AI summaries (currently powered by `MockMarketDataProvider` and deterministic calculations—not an external LLM).
2. **Identifier Generation (`Backend/apps/recommendations/services.py`):**
   - When a recommendation is created, if `recommendation_code` is not supplied, the service generates a unique identifier using `generate_reference_code("REC")` (e.g., `REC-<8_HEX_CHARS>`). (Analysts also have opaque public identifiers generated by `get_analyst_public_identifier()` for `/analysts/` and `/o/<slug>/analysts/<analyst_slug>/` without exposing internal database IDs or emails.)
3. **Submission & Admin Review (`DRAFT -> REVIEW -> PUBLISHED`):**
   - Analysts save a recommendation as `DRAFT` or submit it for `REVIEW` (at least one leg is required per `BR-001`; max legs governed by `SystemSetting` `max_recommendation_legs` defaulting to `10` per `BR-002`; `HISTORICAL` recommendations cannot be published as live per `BR-009`).
   - Non-approver Research Analysts are blocked from transitioning directly to `PUBLISHED`.
   - An **Organization Admin** (or Platform Super Admin) reviews and transitions the recommendation to `PUBLISHED`, recording an immutable `RecommendationHistory` snapshot and an `AdminAuditLog` entry.
4. **Investor Visibility & Entitlement Enforcement (`RecommendationListView`, `RecommendationDetailView`, `initiate_execution`):**
   - `DRAFT` and `REVIEW` recommendations are excluded from subscriber endpoints (`_get_subscriber_recommendations_qs`).
   - **FREE** recommendations (`visibility == "FREE"`) are visible in full to verified organization members.
   - **PREMIUM** and **PLAN** recommendations (`visibility in {"PREMIUM", "PLAN"}`) require `user_has_entitlement(user, required_plan_code=...)` (active, non-expired `UserSubscription` with `recommendation_access=True`, or `ADMIN`/`RESEARCH_ANALYST` staff exemption) to read full leg details or execute (`PREMIUM_SUBSCRIPTION_REQUIRED` / `SUBSCRIPTION_REQUIRED` `403` otherwise).
   - In Flutter (`RecommendationsPreviewSection`, `SuggestionsWorkspace`, `RecommendationDetailScreen`), users browse published suggestions, inspect payoff/charges estimates, and only execute trades after explicit final confirmation.

---

## 11. Information Hub and Organization Portal

WiseInvestor separates **public information consumption** from **organization-scoped content management**:

### Public Information Consumption (No Admin Permissions Required)
- **Web Routes (`/information/` via `Backend/apps/information/web_urls.py`):** Renders index, 11 standard informational pages, FAQs (`/information/faqs/`), Announcements (`/information/announcements/`), and Risk Disclosures (`/information/risk-disclosure/`) scoped by `?organization_slug=<slug>` (or active org context).
- **Public REST APIs (`/api/v1/information/` via `Backend/apps/information/api_urls.py`):** `AllowAny` read-only endpoints for `pages/`, `pages/<slug>/`, `faqs/`, `announcements/`, and `risk-disclosure/`.
- **Flutter User App (`Frontend/lib/apps/user/information/`):** `InformationHubScreen` and dedicated detail screens let both unauthenticated visitors and signed-in users switch organizations (when permitted) and view published pages, FAQs, announcements, and disclosures.
- **Account Help & Support (`HelpSupportSection`):** Provides platform guidance and direct navigation buttons to the Information Hub and FAQs.

### Organization Portal Management (`/o/<slug>/information/`)
Requires authenticated, verified organization membership plus granular Django permissions (`information.*_informationpage`, `information.*_informationfaq`, `information.*_publicannouncement`, `configuration.*_riskdisclosure`, provisioned via migration `0004_grant_information_management_permissions`):
- **11-Page Catalog (`ORG_PORTAL_INFORMATION_PAGE_CATALOG`):** `about-us`, `how-it-works`, `contact-us`, `terms-and-conditions`, `refund-cancellation-policy`, `privacy-policy`, `disclaimer`, `grievance-redressal`, `help-support`, `subscription-information`, and `broker-connection-guide`.
- **Rich-Text Editor & Safe Content Block Contract:** `InformationPageForm` (`Backend/apps/information/forms.py`) and `Backend/apps/information/editor.py` convert rich-text HTML into validated JSON `content_blocks` (`heading`, `paragraph`, `bullet_list`, `numbered_list`, plus preserved `image`, `link`, `call_to_action` blocks—see `Backend/apps/information/CONTENT_BLOCKS.md`). Content is always rendered as escaped text/native Flutter `Text`, never raw HTML.
- **Draft, Publish & Version History:** Only `PUBLISHED` + `is_current=True` pages (and `PUBLISHED` FAQs/Announcements with `published_at <= now`) appear publicly; drafts and archived versions stay hidden. Because published `InformationPage` versions are immutable (`InformationPage.clean()`), editing a published page creates a new draft version (`version + 1`) via `create_next_draft_version()`.
- **Immutable Risk Disclosures:** Active or previously accepted/activated `RiskDisclosure` records cannot be edited in place (`_is_risk_disclosure_immutable`); administrators create a new version instead, and activation validates non-blank title, version, document reference, and content.

---

## 12. API Overview

- **Base URL (Local Dev):**
  - Windows / Web / Desktop: `http://127.0.0.1:8000/api/v1`
  - Android Emulator: `http://10.0.2.2:8000/api/v1`
- **API Version:** `v1` (`/api/v1/`)
- **Authentication:** `Authorization: Bearer <access_token>` (SimpleJWT; `SessionAuthentication` also enabled in `config.settings.dev`)
- **Organization Context Headers:** `X-Organization-Slug: <slug>` and/or `X-Organization-ID: <id>`

### Main Resource Groups (`Backend/config/urls.py`)
| Prefix | App | Auth Requirement | Purpose |
| --- | --- | --- | --- |
| `/api/v1/health/` | `config.urls` | Public (`AllowAny`) | Liveness & DB connectivity check |
| `/api/v1/auth/` | `apps.accounts` | Mixed (Public register/login/OTP/reset; Auth for `me/`, `change-password/`, `logout/`, roles) | Auth, OTP, JWT refresh, Google OAuth2, RBAC roles |
| `/api/v1/organizations/` | `apps.organizations` | `AllowAny` list; `IsVerifiedUser` for `my/`, `<id>/set-default/` | Public org directory & user memberships |
| `/api/v1/users/` | `apps.users` | `IsVerifiedUser` | User profile & risk profile |
| `/api/v1/brokers/` | `apps.brokers` | `IsVerifiedUser` | Broker catalog, OAuth/mock connect, callback, accounts & funds |
| `/api/v1/instruments/` | `apps.instruments` | `IsVerifiedUser` | Exchanges & tradable instruments |
| `/api/v1/market/` | `apps.marketdata` | `IsVerifiedUser` | Indices, quotes, candles, watchlists & price alerts |
| `/api/v1/recommendations/` | `apps.recommendations` | `IsVerifiedUser` (+ entitlement for PREMIUM/PLAN) | Browse recommendations, inspect legs & initiate execution |
| `/api/v1/executions/` | `apps.executions` | `IsVerifiedUser` | Execution history, details & broker reconciliation |
| `/api/v1/orders/` | `apps.orders` | `IsVerifiedUser` | Broker order list, detail & cancellation |
| `/api/v1/portfolio/` | `apps.portfolio` | `IsVerifiedUser` | Portfolio summary, positions, holdings, P&L & sync |
| `/api/v1/analytics/` | `apps.analytics` | `IsVerifiedUser` | Portfolio/trading analytics overview |
| `/api/v1/subscriptions/` | `apps.subscriptions` | `AllowAny` plans; `IsVerifiedUser` for `me/`, `subscribe/` | Subscription plans, user subscriptions & checkout |
| `/api/v1/payments/` | `apps.payments` | `AllowAny` (HMAC signature verified) | Payment gateway webhook callbacks |
| `/api/v1/notifications/` | `apps.notifications` | `IsVerifiedUser` | Notifications & notification preferences |
| `/api/v1/research/` | `apps.research` | `IsVerifiedUser` (+ entitlement for PREMIUM) | Published research articles |
| `/api/v1/reports/` | `apps.reports` | `IsVerifiedUser` | Performance reports |
| `/api/v1/config/` | `apps.configuration` | `IsVerifiedUser` | Active risk disclosures & user acceptance |
| `/api/v1/information/` | `apps.information` | `AllowAny` (org-scoped) | Public pages, FAQs, announcements & risk disclosures |
| `/api/v1/admin/` | `apps.recommendations.admin_urls` | `IsAdminRole` / `IsAdminOrResearchAnalyst` / `IsPlatformSuperAdmin` | Admin & Analyst APIs (orgs, members, users, recommendations, bulk import, research, audit, settings) |

For full request/response schemas, run the backend and visit `/api/docs/` (Swagger UI), `/api/redoc/` (ReDoc), or `/api/schema/`.

---

## 13. Local Development Setup

All commands below assume **Windows PowerShell** from the repository root (`F:\WiseInvestor` or your clone path).

### Prerequisites
- **Python:** `3.12+` (verified with `Python 3.12.10`)
- **Flutter SDK:** `3.50+` / Dart `3.14+` (verified with `Flutter 3.50.1` / `Dart 3.14.0`)
- **Optional:** Redis (not required when `USE_REDIS=False` in dev), PostgreSQL (not required when `DB_ENGINE=sqlite3`), Chrome/Android Emulator/Windows Desktop target for Flutter.

### Backend Setup (Windows PowerShell)
1. **Navigate to `Backend/` and create or activate the virtual environment:**
   ```powershell
   cd Backend
   # If .venv does not exist yet:
   python -m venv .venv
   # Activate or invoke the venv Python directly:
   .\.venv\Scripts\python.exe --version
   ```
2. **Install Python dependencies:**
   ```powershell
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
3. **Create your local `.env` from `.env.example` and replace all placeholder values & credentials:**
   ```powershell
   Copy-Item .env.example .env
   ```
   *(Important: generate your own `DJANGO_SECRET_KEY`, `ENCRYPTION_MASTER_KEY`, and personal SMTP/database values—never reuse sample values in production or commit `.env`.)*
4. **Apply database migrations:**
   ```powershell
   .\.venv\Scripts\python.exe manage.py migrate
   ```
5. **Create a Platform Super Admin (optional for `/superadmin/` & `/django-admin/`) and seed the primary organization:**
   ```powershell
   .\.venv\Scripts\python.exe manage.py createsuperuser
   .\.venv\Scripts\python.exe manage.py seed_sample_organization
   ```
   - `seed_sample_organization` ensures the `SUPERADMIN` platform organization and AiNextech tenant (default `--name "AiNextech" --code 1`) exist and tags unscoped masters. It does not create demo users. Pass `--admin-email` and `--admin-password` only when intentionally provisioning a tenant admin.
   - To idempotently attach an existing user to an active non-platform organization without affecting other records:
     ```powershell
     .\.venv\Scripts\python.exe manage.py associate_user_organization --email user@example.com --organization <org-slug> --dry-run
     ```
6. **Collect static files and start the Django development server:**
   ```powershell
   .\.venv\Scripts\python.exe manage.py collectstatic --noinput
   .\.venv\Scripts\python.exe manage.py runserver 0.0.0.0:8000
   ```
   *(Binding `0.0.0.0:8000` allows both local desktop/browser and Android emulator `10.0.2.2:8000` access. For ASGI WebSocket support `/ws/orders/`, serve `config.asgi:application` with Uvicorn.)*

### Frontend Setup (Windows PowerShell)
1. **Navigate to `Frontend/` and install Dart/Flutter packages:**
   ```powershell
   cd Frontend
   flutter pub get
   ```
   *(No `build_runner` code generation step is needed; `pubspec.yaml` uses pure Dart/Flutter packages.)*
2. **Run the User App (`lib/user_main.dart` / `lib/main.dart`):**
   - **Flutter Web (Chrome):**
     ```powershell
     flutter run -d chrome -t lib/user_main.dart
     ```
   - **Android Emulator** (defaults automatically to `http://10.0.2.2:8000/api/v1` in development):
     ```powershell
     flutter run -t lib/user_main.dart
     ```
   - **Custom API URL or Environment Override:**
     ```powershell
     flutter run -d chrome -t lib/user_main.dart --dart-define=APP_ENV=development --dart-define=API_BASE_URL=http://127.0.0.1:8000/api/v1
     ```
   - **Offline Dashboard Preview (Mock data, no backend needed):**
     ```powershell
     flutter run -d chrome -t lib/user_dashboard_preview_main.dart
     ```

---

### Local broker pilots and UI verification

Use the [local handoff](docs/brokers/LOCAL_DEV_HANDOFF.md) for per-organization setup and the fixed **[frontend](http://127.0.0.1:5173/)** and **[backend health](http://127.0.0.1:8000/api/v1/health/)** addresses.

- **Zerodha:** Kite app setup and sign-in; use the redirect URL shown by WiseInvestor for the intended environment.
- **Dhan:** Local personal app uses the Redirect URL, API Key and Secret, Dhan-hosted consent, and the returned one-time Token ID. Legacy access-token API remains compatible.
- **Shoonya:** Local personal sign-in shows a copyable callback URL and accepts the returned one-time code. The vendor integration is separate.
- **Angel One:** Local personal SmartAPI requires the current six-digit TOTP. The displayed localhost URL is for app registration if the portal asks, not the callback used by the PIN + TOTP flow.
- **Groww:** API Key and Secret with daily Groww approval, verified account identity and encrypted saved credentials. The optional local redirect page is not part of sign-in. The Execution IP check compares the current API server's public IP to the assigned IP; it does not confirm broker allowlisting or enable orders.
- **Upstox:** Setup guidance only in local development unless an approved hosted integration is configured.

No broker postback receiver is provided. Local and mocked verification do not imply a live session, order authorization, or fill. The Investor Profile reads identity from the signed-in account and saves name/mobile changes; the dashboard keeps the portfolio first with frosted cards and solid high-contrast alternatives.

---

## 14. Environment Configuration

### Backend Environment (`Backend/.env` -> `Backend/config/settings/base.py`)
`Backend/config/settings/base.py` reads variables from `Backend/.env` using `django-environ`. Reference `Backend/.env.example` for the full list of supported keys:
- **Core:** `DJANGO_SETTINGS_MODULE` (`config.settings.dev` / `config.settings.prod`), `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS`, `PUBLIC_BASE_URL`
- **Database (Required; zero-setup default):** `DB_ENGINE=sqlite3` (`SQLITE_PATH=db.sqlite3`) by default, or `DB_ENGINE=postgresql` (`POSTGRES_*`) / `DATABASE_URL`
- **Redis & Celery (Optional in local dev):** `USE_REDIS=False` in `dev.py` switches Django cache to `LocMemCache`, Channels to `InMemoryChannelLayer`, OTP storage to Django cache (`OTP_USE_DJANGO_CACHE=True`), and Celery to synchronous eager execution (`CELERY_TASK_ALWAYS_EAGER=True`). Set `USE_REDIS=True` with `REDIS_URL`, `CACHE_REDIS_URL`, `CHANNEL_LAYERS_REDIS_URL`, `CELERY_BROKER_URL`, and `CELERY_RESULT_BACKEND` when running Redis/Celery workers.
- **Email / OTP / OAuth2 (Optional in local dev):** When `EMAIL_HOST_USER` and `EMAIL_BACKEND` are unset in `dev.py`, Django falls back to `console.EmailBackend` so OTP emails print in the backend terminal. Set SMTP settings (`EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`) for real email delivery, and `GOOGLE_OAUTH_CLIENT_IDS` for Google sign-in.
- **Encryption & Flags:** `ENCRYPTION_MASTER_KEY` (Fernet base64 key; dev derives a fallback from `SECRET_KEY` when `DEBUG=True`), `ENCRYPTION_FALLBACK_KEYS`, `FEATURE_AUTOMATED_EXECUTION_ENABLED=False`, `MOCK_BROKER_ENABLED=True`.

> **Security Warning:** Never commit `.env` or put real passwords, SMTP app passwords, or encryption keys in documentation or version control. Replace any sample values before use.

### Frontend API Configuration (`Frontend/lib/core/config/app_environment.dart`)
Compiled via `--dart-define`:
- `APP_ENV`: `development` (default), `staging`, or `production`
- `API_BASE_URL`: Optional override. When omitted in `development`, Android uses `http://10.0.2.2:8000/api/v1` and Web/Desktop use `http://127.0.0.1:8000/api/v1`.

---

## 15. Testing and Quality Checks

Commands below match the repository's Django and Flutter configuration (run from the respective `Backend/` or `Frontend/` directory):

### Backend (`Backend/`)
```powershell
# Django system checks
.\.venv\Scripts\python.exe manage.py check

# Check for ungenerated model migrations
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run

# Inspect migration status
.\.venv\Scripts\python.exe manage.py showmigrations

# Run Django test suite using isolated in-memory test settings
.\.venv\Scripts\python.exe manage.py test --settings=config.settings.test

# Run a targeted test module (example: Information Management or Accounts)
.\.venv\Scripts\python.exe manage.py test apps.organizations.test_information_management --settings=config.settings.test
.\.venv\Scripts\python.exe manage.py test apps.accounts.tests --settings=config.settings.test
```
*(Optional: `pytest` and `pytest-django` are also listed in `Backend/requirements.txt`.)*

### Frontend (`Frontend/`)
```powershell
# Static analyzer & lint rules (analysis_options.yaml)
flutter analyze

# Run full Flutter test suite
flutter test

# Run targeted test suites
flutter test test/auth_ui/
flutter test test/user_app/information/
```

---

## 16. Graphify and AI-Assisted Development

WiseInvestor integrates **Graphify** workspace rules, workflows, and skills to accelerate codebase navigation without blind repository-wide scanning:
- **Rules:** `.agents/rules/graphify.md`
- **Skill Guide:** `.agents/skills/graphify/SKILL.md`
- **Workflow:** `.agents/workflows/graphify.md`

### Workflow Expectations
1. **Graphify-first exploration:** When a generated knowledge graph exists under `graphify-out/` (`graphify-out/graph.json`), use Graphify lookups (`query`, `explain`, `path`, `callers`, `callees`, `importers`, `tests`, `outline`) first to locate relevant files and dependencies.
2. **Source verification is mandatory:** Graph relationships are navigation evidence only—always inspect the actual source files before drawing architectural conclusions or making edits.
3. **Incremental graph maintenance:** Run `graphify update .` after meaningful code modifications so the local graph stays aligned with source code.
4. **Ignore/commit awareness:** Do not assume generated `graphify-out/` artifacts are committed to git; check `git status` and `.gitignore` before staging files.

---

## 17. Security and Development Guidelines

- **Never commit secrets or local state:** Never commit `.env`, API keys, SMTP app passwords, Fernet keys, or local SQLite database files (`Backend/db.sqlite3`).
- **Preserve tenant isolation:** Every organization-scoped query, portal view, API endpoint, and Django Admin screen must scope data to `request.organization` or verified `OrganizationMembership` unless the actor is explicitly a Platform Super Admin.
- **Maintain role separation:** Never conflate global `USER` / `SUPER_ADMIN` roles with organization-scoped `OrganizationMembership` roles, and never allow public registration to grant privileged roles.
- **Enforce entitlements & trade safety:** Keep FREE vs. PREMIUM/PLAN checks (`user_has_entitlement`) intact, keep `AUTOMATED_EXECUTION_ENABLED` disabled unless explicitly approved, and preserve explicit user confirmation prior to order placement.
- **Keep migrations clean:** Always generate and review Django migrations for schema changes (`makemigrations`) rather than editing databases manually.
- **Respect module boundaries:** Keep frontend-only UI/state changes inside `Frontend/` unless a backend change is explicitly required.
- **Verify before committing:** Add or update tests alongside behavior changes, run Django checks/tests and `flutter analyze` / `flutter test`, and inspect `git diff` / `git diff --check` before committing.

---

## 18. Current Implementation Status / Roadmap

| Area | Current Status | Notes |
| --- | --- | --- |
| **Multi-tenant Organizations & RBAC** | Implemented | `Organization`, `OrganizationMembership`, header/context resolution, tenant-scoped portals, and Django Admin mixins. |
| **Auth, OTP, JWT & Password Recovery** | Implemented | Email/password + OTP registration/login, password reset, JWT rotation/blacklisting. Google OAuth2 backend & Flutter `AuthService` methods exist; UI currently centers on email/password and OTP screens. |
| **Organization & Super Admin Portals** | Implemented | Server-rendered HTML portals at `/superadmin/`, `/o/<slug>/`, `/o/<slug>/workspace/`, `/o/<slug>/information/`, and `/analysts/`. |
| **Information Hub (CMS + Public Web/API/Flutter)** | Implemented | 11-page catalog with rich-text editor, FAQs, announcements, and immutable risk disclosures across Backend and Flutter. |
| **Recommendations, History & Deterministic Workbench** | Implemented (Mock Market Feed) | Authoring, `REC-*` code generation, review/publish workflow, versioning, bulk CSV/XLSX import, and technical/payoff/deterministic AI summary workbench. |
| **Market Data Provider** | **Mocked** | `get_market_data_provider()` (`Backend/integrations/marketdata/mock.py`) returns `MockMarketDataProvider` (`MOCK_FEED`). No live market data vendor feed is integrated yet. |
| **Broker Execution & Portfolio Sync** | Mock workflows, implemented Zerodha/Dhan adapters, and local account pilots | Shoonya, Angel One and Groww personal flows have local requirements; Upstox stays setup-only without an authorized hosted app. Mock tests do not prove live account or order readiness. See the [setup comparison](docs/brokers/BROKER_SETUP_COMPARISON.md). |
| **Subscriptions & Payments** | **Backend Mock / Frontend Placeholder** | Backend provides entitlement checking (`user_has_entitlement`), plan/subscription models, and `MockPaymentGatewayAdapter` (`MOCK_PAY`). Flutter `SubscriptionScreen` is currently a **"Coming Soon"** placeholder with no active checkout/gateway integration. |
| **Flutter Admin App** | **Not Implemented (Planned/Partial Enum)** | `AppFlavor.admin` exists in `app_environment.dart`, but no admin Flutter app exists; admin workflows are served by Django web portals. |

---

## 19. Contribution Workflow

1. **Understand the architecture:** Review Sections 4, 8, 9, and 10 of this README and relevant backend/frontend module docs.
2. **Locate dependencies with Graphify:** Query the local Graphify graph (`graphify query` / `callers` / `importers`) to identify affected modules.
3. **Inspect authoritative source code:** Read the target Python/Dart/template files and their existing tests directly.
4. **Make scoped changes:** Respect tenant isolation, role boundaries, and `Backend/` vs. `Frontend/` scope.
5. **Run verification:**
   - Backend: `manage.py check`, `manage.py makemigrations --check --dry-run`, `manage.py test --settings=config.settings.test`
   - Frontend: `flutter analyze`, `flutter test`
6. **Maintain the graph & review the diff:** Run `graphify update .` after code edits, inspect `git status` and `git diff --check`, and ensure no `.env`, local database, or unintended artifacts are staged before committing with a clear message.

---

## 20. Documentation References

- **Backend Overview:** [`Backend/README.md`](Backend/README.md)
- **Backend Environment Template:** [`Backend/.env.example`](Backend/.env.example)
- **Public Content Block Contract:** [`Backend/apps/information/CONTENT_BLOCKS.md`](Backend/apps/information/CONTENT_BLOCKS.md)
- **Zerodha Live Connection Readiness:** [`docs/brokers/ZERODHA_LIVE_CONNECTION_READINESS.md`](docs/brokers/ZERODHA_LIVE_CONNECTION_READINESS.md)
- **Frontend Starter Notes:** [`Frontend/README.md`](Frontend/README.md)
- **Graphify Rules & Workflow:** [`.agents/rules/graphify.md`](.agents/rules/graphify.md), [`.agents/workflows/graphify.md`](.agents/workflows/graphify.md), [`.agents/skills/graphify/SKILL.md`](.agents/skills/graphify/SKILL.md)
- **Interactive OpenAPI Docs (when backend server is running):** `http://127.0.0.1:8000/api/docs/` and `http://127.0.0.1:8000/api/redoc/`

## Skydive made the following changes today (19 December 2026)

Stopped a stale duplicate Django listener on 127.0.0.1:8000. After the user re-entered credentials, verified Kite Connect and manual sync succeeded.

The Kite Connect 500 traceback showed a failure to decrypt the stored API key. Its underlying cause was not proven; the user re-entered credentials, after which the connection and sync worked.

The RELIANCE execution returned HTTP 500 because the BrokerInstrument lookup referenced the missing broker_instruments.broker_exchange_token column. After an integrity-checked SQLite backup, applied the targeted instruments 0004_brokerinstrument_broker_exchange_token_and_more migration. A read-only full BrokerInstrument query succeeded afterward; this verified the missing-column fix, not end-to-end order placement.

The failed attempt remained Pending because instrument mapping and order-request preparation were outside the per-leg exception handler. Extended the handler in Backend/apps/executions/services.py to cover those pre-submission steps, so failures are recorded on the leg and the execution status is recomputed. Added Backend/apps/executions/tests_preflight.py; python manage.py test apps.executions.tests_preflight passed with a mocked mapping failure and confirmed no adapter order call.

After another integrity-checked SQLite backup, corrected only the stale RELIANCE execution EXE-D4AC77FE: its sole leg had zero fills and no BrokerOrder records. The execution now shows Failed and the leg Rejected with a pre-submission lookup-failure remark. No live order was placed or retried.

## 20 December 2026 — V55 paper trading and bug fixes

### Analyst and subscriber workflow

- Added V55 Paper Trader to the research workspace and recommendations pages. Analysts can connect or reconnect Kite from the portal and start the worker. The Kite callback retains the analyst session. Market data uses organization-specific session files. Updated Zerodha instrument mapping queries.
- Added the NSE scanner, strategy rules and paper journal. V55 waits for the first 15-minute candle to close, allows entries from 09:30 to 09:40 IST, risks 0.5% per trade and limits entries to three per day.
- Analysts can review a signal and publish a paper recommendation. Entry Max automatically follows Entry Min plus 1%, rounded half up to the nearest paise. The field is read-only and the server validates it.
- Added PaperCall and PaperFill records, API routes and the Flutter subscriber feed. **Place Paper Trade** records a simulated fill. V55 sends no real orders. Apply the recommendations migration 0004_papercall_paperfill before using this feature on an existing database.

### Eleven bug fixes

1. Stopped organization admin memberships from granting global admin access. Review existing global grants separately. The fix preserves existing roles.
2. Assigned single-organization staff content to the matching organization and required a choice when multiple memberships apply.
3. Restored the Brokers sidebar link for authorized users.
4. Linked Organisation Settings from the dashboard for authorized users.
5. Restored the Index filter in the instrument master.
6. Rejected NaN and infinite values in historical recommendation imports.
7. Used completed candle times to prevent delayed data from appearing fresh. Rejected stale, future and invalid snapshots.
8. Protected damaged paper journals from overwrite and blocked new entries until recovery.
9. Released the run lock after worker startup failure so analysts can retry.
10. Returned HTTP 400 for invalid paper trade payload types.
11. Prevented delayed feed responses from hiding confirmed fills and guarded against repeat taps.

### Verification and maintenance

Updated broker, permission, market data and workbench tests. Made visual captures portable, mocked preferences, clarified Python imports and exception handling, and fixed a Dart formatting warning.

- 244 Django tests and 345 distinct Flutter tests passed, including 36 visual captures. Dart analysis found no issues.
- All 79 Django templates compiled. Migration drift and three JavaScript syntax checks passed.
- Historical replay reproduced all 690 saved trades. Live market execution and production data were outside this test run.

See the [detailed bug log](docs/bug-log-2026-12-20.md) for regression coverage and remaining risks.

## 20 December 2026, 7:13 PM IST — Publishing and recommendation screens

### Two independent publishing workflows

- **V55 paper feed.** Once the analyst connects Kite and starts the local worker, V55 publishes fresh, pending signals during the 09:30–09:40 IST entry window. It validates prices and prevents duplicate calls for the same organization, symbol and day. A unique, fresh Kite observation also creates an idempotent draft in the canonical Recommendation lifecycle; the scanner does not publish it. Existing review/Save & Publish approval and investor order confirmation remain required. Subscribers still choose **Place paper trade** for the separate simulation. No broker order is sent by the scanner.
- **Live recommendations.** Organization admins with settings access can enable **Auto-publish recommendations** in Organisation Settings. It defaults to off. When on, analysts can use **Save & Publish** or **Publish now** without a separate review. Publication is recorded in version history. Saving a draft, submitting historical records or enabling the switch does not publish existing items. A previously opened review form still submits for review.
- The switch uses the existing organization settings table. No new migration is required. AiNextech enabled it locally. Git does not transfer this setting or demo records to other environments.

### Analyst and subscriber screens

- Replaced the wide strategy legs table with responsive sections for each instrument, quantity, entry range, target, stop-loss and notes. Missing prices show “Not set”. Strategy details and workflow controls sit alongside the legs on desktop. Mobile history uses stacked rows and timestamps use IST.
- Added five-minute suggestions from 09:15 to 15:30 IST for both start and end times. Analysts can still type exact minutes.
- Updated the Flutter paper card to show the organization, simulated nature of the trade, entry range, deadline, stop-loss, target and analyst note. A successful fill replaces the button with quantity and price.

### Verification

- 22 targeted Django tests and two Flutter widget tests passed. Browser checks covered 1440 px and 390 px layouts and both time fields.
- The local RELIANCE demo used a separate paper call. An isolated subscriber preview simulated 09:34 IST and confirmed 41 shares at ₹501. The original live record remained in review. No live execution was tested.

## 21 December 2026 — V55 wallets, order checks and market catalog

Changes in [016db8e](https://github.com/Ishan-113/WiseInvestor/commit/016db8e) build on the Dhan and analyst quote work through `c5a0861`. See the [review notes](LOCAL_REVIEW_2026-12-21.md) for setup and test history.

### Upgrade and paper trading

Back up the database. From `Backend/` with the project environment active, run `python manage.py migrate --settings=config.settings.dev` for local development. This applies pending migrations including `0005_subscriber_settlement` and `0006_virtual_wallets`. Broker sessions and local instrument imports stay on each machine.

- Subscribers can place a paper trade in one or all eligible virtual wallets (₹20,000, ₹1 lakh, ₹3 lakh or ₹5 lakh). Each wallet sizes independently using a 0.5% risk budget, available cash, a 0.2% estimated round-trip cost and a three-entry daily limit.
- The worker tracks subscriber fills separately from the strategy position, including partial exits and final net P&L. Keep the backend running until settlement. Interrupted tracking can leave exits unconfirmed.
- After connecting Kite and starting the worker before 09:30 IST, V55 screens NSE equities and monitors qualifying candidates for entries until 09:40 IST. A completed session can have zero trades, which the V55 panel reports explicitly.
- To verify a session on Windows, inspect `%LOCALAPPDATA%/WiseInvestor/V55/<organization-id>/<YYYY-MM-DD>.json`. Check `complete`, `asof`, `missing_quotes`, `trades` and both balances. Compare with PaperCall and PaperFill records for the same organization and date. New snapshots also include scanner totals and grouped symbol outcomes under `scanner`. Older snapshots may not have this section.

### Analyst and subscriber changes

- The Super Admin master is reference-only. The analyst form supports Kite reconnection, quote retry, stale labels and entry-based estimates. Take profit and stop loss use absolute prices.
- Equity uses NSE/BSE and MIS/CNC. Futures and options use compatible derivative exchanges and MIS/NRML. Server checks reject incompatible combinations and legacy NRML equity legs are mapped by validity.
- Improved callback copying, return-to-dashboard navigation, portfolio refresh and error handling for expired sessions and quote permissions.
- The Market catalog and search use instrument metadata. Featured NSE stocks appear first. Numeric prefixes remain searchable. Benchmark labels are references only. Price columns, movers, charts and session indicators were removed from these screens.

**Live order warning.** Confirm & Place All can submit real entries. The MIS and CNC exit preview and offline replay are mock tests only. Automatic live exit protection is not active. Set exits separately at the broker.

### Verification

The final catalog checks passed 16 focused Flutter tests and local sorting and search checks. The wider Flutter run ran out of memory. Live broker exits remain unverified.

## 21 December 2026 - V55 scanner report and Zerodha entry limits

Changes in [70c7cb3](https://github.com/Ishan-113/WiseInvestor/commit/70c7cb3).

- **V55 scanner:** The analyst dashboard shows scan totals and links to a searchable, filterable report in V55 Paper Trader. New journal snapshots record symbol outcomes and reasons, including missing data, rejected setups and paper entries. Completed zero-trade sessions now show an explicit result instead of a waiting message.
- **Zerodha equity entries:** Regular-session assisted entries use a limit based on the published recommendation range: the lower bound for buys, the upper bound for sells, or the only bound available. The backend rechecks the limit and tick size before submission. The confirmation screen shows the limit and order value before fees, disables confirmation if an entry price is missing, and warns that orders can remain open or fill partially.
- **Recommendation version:** The Flutter order request now passes the recommendation version when available, and the backend serializer accepts it.

**Verification:** Python syntax checks passed for all 10 changed Python files. The commit adds regression cases for the scanner and order handling; the full app test suite and live broker execution were not run for this push.


## Payment gateway setup

[Subscription payment gateway handover](docs/payments/GATEWAY_HANDOFF.md) (merchant credentials and settlement account intentionally unconfigured).
