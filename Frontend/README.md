# WiseInvestor Frontend

Flutter client application (`Frontend/`) for end investors on WiseInvestor, connecting to the Django REST backend (`/api/v1/`).

> For full cross-repository architecture, backend setup, and multi-tenant workflows, see the root [`../README.md`](../README.md).

---

## Purpose & Architecture Scope

- **User App (`Frontend/lib/apps/user/`):** Implements organization-aware authentication (password, OTP, registration OTP verification, password recovery), public Information Hub browsing, markets/watchlists, investment dashboard, published trade recommendations with explicit trade confirmation, broker connection/onboarding, portfolio views, and notifications.
- **Admin Flavor Note:** `AppFlavor` in `lib/core/config/app_environment.dart` defines both `user` and `admin`, but only the **User App** is implemented in Flutter. Platform Super Admin, Organization Admin, and Research Analyst workflows are served by the Django web portals (`/superadmin/` and `/o/<slug>/`).
- **Placeholder Screens:** `SubscriptionScreen` (`lib/apps/user/account/screens/subscription_screen.dart`) is currently a `"Subscription Management — Coming Soon"` placeholder.

---

## Entry Points (`Frontend/lib/`)

| File | Purpose |
| --- | --- |
| `lib/main.dart` | Default Flutter entry point; delegates immediately to `lib/user_main.dart`. |
| `lib/user_main.dart` | Primary User App entry point initializing `AppBootstrap.initialize(flavor: AppFlavor.user)` and launching `UserApp`. |
| `lib/user_dashboard_preview_main.dart` | Development preview entry point rendering `UserDashboardScaffold` with mock repositories (no backend required). |
| `lib/component_gallery_main.dart` | Development entry point showcasing shared design-system components. |

---

## Bootstrap, Routing, Authentication & API Config

- **Environment & Base URL (`lib/core/config/app_environment.dart`):** Configured at compile/run time via `--dart-define`:
  - `APP_ENV`: `development` (default), `staging`, or `production`.
  - `API_BASE_URL`: Optional override. In `development`, Android defaults to `http://10.0.2.2:8000/api/v1` and Web/Desktop default to `http://127.0.0.1:8000/api/v1`.
- **Bootstrap (`lib/core/services/app_bootstrap.dart`):** Instantiates `AppConfig`, `SecureStorageService`, `AuthService`, `ApiClient`, `AuthApiService`, `OrganizationApiService`, and `OrganizationContextController`, then restores persisted sessions (`authService.restoreSession()`).
- **Networking & Tenant Headers (`lib/core/network/api_client.dart`):** Attaches `Authorization: Bearer <token>`, `X-Organization-Slug`, and/or `X-Organization-ID` headers and performs single-flight JWT refresh on `401` responses.
- **Navigation & Gates (`lib/apps/user/navigation/user_router.dart`, `user_routes.dart`):**
  - **Public routes:** `/login`, `/login/otp`, `/register`, `/register/verify`, `/password-recovery`, and `/information/*` (`/information`, `/information/page`, `/information/faqs`, `/information/announcements`, `/information/announcements/detail`, `/information/risk-disclosure`).
  - **Protected flow:** `AuthGate` → `BrokerOnboardingGate` → `UserHomeScreen` (`UserDashboardScaffold`), allowing users to connect a broker or skip onboarding locally via `SharedPreferences`.

---

## Directory Structure (`Frontend/`)

```text
Frontend/
├── lib/
│   ├── main.dart                           # Delegates to user_main.dart
│   ├── user_main.dart                      # Production/configurable User App entry point
│   ├── user_dashboard_preview_main.dart    # Mock-backed dashboard preview
│   ├── component_gallery_main.dart         # Shared UI component gallery
│   ├── core/
│   │   ├── authentication/                 # AuthService, AuthApiService, session models
│   │   ├── config/                         # AppEnvironment, AppFlavor, AppConfig
│   │   ├── models/                         # Shared core API/user/portfolio models
│   │   ├── network/                        # ApiClient & ApiException (JWT refresh + org headers)
│   │   ├── organizations/                  # OrganizationApiService & OrganizationContextController
│   │   ├── services/                       # AppBootstrap wiring
│   │   └── storage/                        # SecureStorageService wrapper
│   ├── apps/user/
│   │   ├── app/                            # UserApp root & UserTheme
│   │   ├── navigation/                     # UserRoutes & UserRouter
│   │   ├── screens/                        # Auth screens, BrokerOnboardingScreen, UserHomeScreen
│   │   ├── shared/                         # BrokerOnboardingGate, BrokerBoundary, API parsing
│   │   ├── account/                        # Profile, broker accounts, help/support, subscription placeholder
│   │   ├── dashboard/                      # UserDashboardScaffold & dashboard repository
│   │   ├── information/                    # Public Information Hub UI & repositories
│   │   ├── markets/                        # Indices, quotes, candles & market screens
│   │   ├── notifications/                  # Notifications list & preferences
│   │   ├── portfolio/                      # Holdings, positions & P&L widgets/repos
│   │   ├── recommendations/                # Suggestions workspace, payoff & detail screens
│   │   ├── trading/                        # Order execution confirmation & order-book flows
│   │   └── watchlist/                      # Watchlist management screens & repositories
│   └── shared/
│       ├── authentication/                 # Reusable auth forms, OTP forms & organization selector
│       ├── components/                     # Buttons, cards, inputs, tables, feedback & layout helpers
│       ├── themes/                         # Colors, typography, spacing, semantic colors & ThemeController
│       ├── utilities/                      # AppLogger
│       └── widgets/                        # AppIdentityScaffold
└── test/                                   # Unit, auth UI, widget, repository & visual capture tests
```

---

## Local Setup & Commands (PowerShell, inside `Frontend/`)

1. **Install Dependencies:**
   ```powershell
   cd Frontend
   flutter pub get
   ```
   *(Verified with Flutter `3.50.1` / Dart `3.14.0`.)*

2. **Run the Application:**
   ```powershell
   # Flutter Web (Chrome) against local Django backend
   flutter run -d chrome -t lib/user_main.dart

   # Android Emulator (uses http://10.0.2.2:8000/api/v1 in development)
   flutter run -t lib/user_main.dart

   # Explicit API_BASE_URL / APP_ENV override
   flutter run -d chrome -t lib/user_main.dart --dart-define=APP_ENV=development --dart-define=API_BASE_URL=http://127.0.0.1:8000/api/v1

   # Offline dashboard preview (mock repositories)
   flutter run -d chrome -t lib/user_dashboard_preview_main.dart
   ```

3. **Analyze & Test:**
   ```powershell
   flutter analyze
   flutter test
   ```
   Targeted suites:
   ```powershell
   flutter test test/auth_ui/
   flutter test test/user_app/information/
   ```

### Fast localhost preview (compiled Flutter Web)

From `Frontend`, run `powershell -ExecutionPolicy Bypass -File .\run_preview.ps1` to build the optimized web app and serve it on `http://127.0.0.1:5173/`. Stop the old server on that port first. The first build takes time; subsequent page visits load the compiled JS rather than the debug module graph. Use `-ReuseBuild` to serve the same build without compiling again. Rebuild after editing Dart; use `run_dev.ps1` for hot reload. The preview is loopback-only, supports direct `/p/<slug>/landing` and login/register paths, preserves broker callback files, and revalidates cached assets. Backend must run on port 8000. This is development preview tooling, not production hosting.
