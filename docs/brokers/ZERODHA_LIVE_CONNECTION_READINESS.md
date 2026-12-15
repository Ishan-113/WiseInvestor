# WiseInvestor — Zerodha Kite Connect v3 Live-Connection Readiness

This document specifies the exact configuration, OAuth callback routes, security controls, database catalog activation steps, and verification status required before connecting a real Zerodha Kite Connect v3 developer application in WiseInvestor.

---

## 1. Exact Callback Routes and HTTP Methods

| Endpoint | URL Path | Auth & Permissions | Purpose |
|---|---|---|---|
| Authenticated OAuth Completion | `/api/v1/brokers/callback/` (`brokers:broker-callback`) | Requires verified WiseInvestor user JWT (`IsVerifiedUser`) + optional `X-Organization-ID` header | Validates single-use `state`, verifies user/organization/broker ownership, computes Kite SHA-256 checksum, exchanges `request_token` server-side for `access_token`, encrypts tokens, and persists `UserBrokerAccount`. Accepts `GET` and `POST`. |
| Browser HTML Redirect Relay | `/api/v1/brokers/callback/relay/` (`brokers:broker-callback-relay`) | Public, stateless (`authentication_classes = []`, `permission_classes = [AllowAny]`) | Landing target when Zerodha redirects the external browser over `http://` or `https://`. Performs zero DB/cache writes and zero token exchange. Renders a `no-store` / `no-referrer` / HTML-escaped relay page with an `Open in WiseInvestor App` deep link (`wiseinvestor://broker-callback?...`) and copyable Callback URL / Request Token inputs for desktop/web fallback. Accepts `GET` only. |

Accepted callback parameters on `/api/v1/brokers/callback/`:
- `broker_code` (optional when `state` is present; validated to match `state` broker if supplied)
- `state` (required single-use opaque state from `POST /api/v1/brokers/connect/` unless `BROKER_ALLOW_STATELESS_CALLBACK=True` in isolated tests)
- `request_token` (required when authorization succeeds)
- `status`, `action`, `error`, `error_description`, `message` (cancellation/decline detection)
- `client_id`, `account_alias` (optional client ID consistency check and alias override)

---

## 2. Exact Redirect URL Construction & Kite Console Alignment

`ZERODHA_REDIRECT_URL` in WiseInvestor must match the **Redirect URL** configured in your Kite Connect Developer Console **character-for-character** (including scheme, host, port, and trailing slash).

Recommended deployment URL formats:
- **Production Web + Mobile Hybrid (Recommended):**
  `https://<your-api-domain>/api/v1/brokers/callback/relay/`
  - Browser lands on `BrokerCallbackRelayView` (`/api/v1/brokers/callback/relay/`), receives `Cache-Control: no-store` and `Referrer-Policy: no-referrer`, and hands control back to the authenticated Flutter app either via `wiseinvestor://broker-callback?...` (Android/mobile deep link) or copy/paste of the full callback URL into the connection completion dialog (Windows/Web/Desktop fallback).
- **Direct Android Deep Link (Mobile-only setups):**
  `wiseinvestor://broker-callback`
  - Android `MainActivity.kt` intercepts `wiseinvestor://broker-callback` via `intent-filter`, delivers parameters over `MethodChannel('wiseinvestor/broker_auth')`, and Flutter submits them with JWT + `X-Organization-ID` headers to `POST /api/v1/brokers/callback/`.
- **Local Development (`DEBUG=True`):**
  `http://127.0.0.1:8000/api/v1/brokers/callback/relay/` or `http://localhost:8000/api/v1/brokers/callback/relay/` (or `http://10.0.2.2:8000/api/v1/brokers/callback/relay/` for Android emulator testing).

Validation enforced by `ZerodhaBrokerAdapter.validate_configuration()`:
- When `DEBUG=False`, `ZERODHA_REDIRECT_URL` MUST use `https://<host>/...` or `wiseinvestor://broker-callback`. Non-HTTPS `http://` URLs are rejected.
- When `DEBUG=True`, `http://` is permitted **only** for loopback hosts (`localhost`, `127.0.0.1`, `10.0.2.2`, `::1`).
- URLs containing whitespace or `<placeholder>` tokens are rejected without leaking secret values.

---

## 3. Local Environment Variable Names

All Zerodha credentials are server-side Django settings loaded via `Backend/config/settings/base.py`. Leave secrets out of Flutter source, `.env.example`, Git commits, and logs.

Reference placeholders in `Backend/.env.example`:
- `ZERODHA_API_KEY=` — Kite Connect app `api_key` (sent in Kite login query string and `token api_key:access_token` API header).
- `ZERODHA_API_SECRET=` — Kite Connect app `api_secret` (**never** exposed to Flutter, catalog APIs, exceptions, or logs; used only server-side to compute `SHA-256(api_key + request_token + api_secret)`).
- `ZERODHA_REDIRECT_URL=` — Exact Redirect URL registered in Kite Connect Developer Console (see Section 2).
- `ZERODHA_API_BASE_URL=https://api.kite.trade` — Must remain `https://`.
- `ZERODHA_LOGIN_URL=https://kite.zerodha.com/connect/login` — Must remain `https://`.
- `ZERODHA_TIMEOUT_SECONDS=10` — Finite positive HTTP request timeout in seconds.
- `ZERODHA_RATE_LIMIT_RPS=10` — Shared per-API-key ceiling across users sharing the app key (`>= 1`).

---

## 4. Database Catalog Readiness & Activation Procedure

Fresh databases automatically seed `MOCK`, `ZERODHA` (active, read-only), `ANGELONE`, `UPSTOX`, and `DHAN` (inactive) via `post_migrate` (`apps.brokers.apps._seed_default_brokers`). For existing local databases or pre-flight audits, use the management commands in `Backend`:

1. **Read-only readiness audit (safe, zero DB writes):**
   ```powershell
   cd F:\WiseInvestor\Backend
   .\.venv\Scripts\python.exe manage.py check_zerodha_readiness --settings=config.settings.dev
   ```
   Pass `--strict` in CI/staging to exit non-zero when any config key or catalog check fails.

2. **Preview DB catalog changes without modifying anything (default dry-run):**
   ```powershell
   .\.venv\Scripts\python.exe manage.py activate_zerodha_catalog --settings=config.settings.dev
   ```

3. **Explicitly apply global `ZERODHA` catalog activation/repair:**
   ```powershell
   .\.venv\Scripts\python.exe manage.py activate_zerodha_catalog --apply --settings=config.settings.dev
   ```
   Safety guarantees enforced by `activate_zerodha_catalog`:
   - Refuses to mutate anything if duplicate global (`organization IS NULL`) `ZERODHA` rows exist.
   - Enforces `is_active=True`, `is_public=True`, `supports_orders=False`, `supports_quotes=False`, `supports_websocket=False`, `supports_funds=True`, `supports_holdings=True`, `supports_positions=True`, and `configuration.read_only=True`.
   - Leaves `MOCK` untouched and active; leaves `ANGELONE`, `UPSTOX`, and `DHAN` untouched and inactive.

---

## 5. Development vs. Production HTTPS & Cache Requirements

### HTTPS / Transport
- **Local Development (`config.settings.dev`, `DEBUG=True`):** Loopback `http://127.0.0.1:8000/api/v1/brokers/callback/relay/` or `wiseinvestor://broker-callback` is permitted cleanly. Upstream calls to `ZERODHA_API_BASE_URL` and `ZERODHA_LOGIN_URL` still enforce `https://`.
- **Production (`config.settings.prod`, `DEBUG=False`):** Enforces `SECURE_SSL_REDIRECT=True`, `SESSION_COOKIE_SECURE=True`, `CSRF_COOKIE_SECURE=True`, valid `ENCRYPTION_MASTER_KEY`, HTTPS `ZERODHA_REDIRECT_URL` (or `wiseinvestor://broker-callback`), and non-empty `DJANGO_ALLOWED_HOSTS`.

### Shared API-Key Rate Limiting (`SharedApiKeyRateLimiter`)
Because Kite Connect rate-limits API keys across all users on the platform app:
- **Production (`RedisCache` via `config.settings.base` / `USE_REDIS=True`):** `SharedApiKeyRateLimiter` executes an atomic Redis Lua `INCR` + `PEXPIRE` fixed-window script via `redis.Redis` (`backend._cache.get_client(cache_key, write=True).eval(...)`). This enforces `ZERODHA_RATE_LIMIT_RPS` **across OS workers/containers** sharing `ZERODHA_API_KEY`.
- **Single-process Development/Test (`USE_REDIS=False`, `LocMemCache`):** Falls back to a `threading.RLock()`-synchronized fixed-window counter in local process memory. **Note:** `LocMemCache` enforces limits across concurrent threads within one process, **not** across multiple OS worker processes; always run Redis in multi-worker production (`check_zerodha_readiness` outputs whether `is_distributed=True`).

---

## 6. First Real Developer-Account Connection Test Procedure

Complete these steps only when ready to connect a real Kite Connect v3 app:

1. In Kite Connect Developer Console, create/configure the app and set Redirect URL to the exact URL matching `ZERODHA_REDIRECT_URL` (for example `http://127.0.0.1:8000/api/v1/brokers/callback/relay/` locally or `https://<domain>/api/v1/brokers/callback/relay/` on staging/prod).
2. Populate `ZERODHA_API_KEY`, `ZERODHA_API_SECRET`, and `ZERODHA_REDIRECT_URL` in `Backend/.env` (never commit `.env`).
3. Ensure DB catalog is ready:
   - Run `.\.venv\Scripts\python.exe manage.py check_zerodha_readiness --settings=config.settings.dev --strict`
   - If the output says `ZERODHA` is inactive, run `activate_zerodha_catalog --apply`.
4. Start backend server (and Redis if testing distributed throttling) and log in via Flutter (`user_app`).
5. Navigate to **Account -> Broker Connections -> Zerodha Kite Connect -> Connect**:
   - Confirm browser/CustomTabs opens `https://kite.zerodha.com/connect/login?v=3&api_key=...` (without `api_secret` anywhere in URL/logs).
   - Sign in with real Zerodha credentials and grant consent.
6. Complete callback:
   - **Mobile:** deep link triggers automatically and posts `request_token` + `state` to `/api/v1/brokers/callback/`.
   - **Web/Desktop:** copy the full Callback URL from the `/api/v1/brokers/callback/relay/` page and paste it into WiseInvestor's completion dialog.
7. Verify post-connect state:
   - Account status becomes `CONNECTED`, `token_expires_at` is set to the next `06:00 IST` reset boundary (`00:30 UTC`), and `MOCK` sandbox remains unaffected.
   - Trigger read-only sync and inspect profile, funds/margins, holdings, and `net` vs `day` positions.
   - Verify any execution attempt against the Zerodha account is blocked with `BROKER_TRADING_NOT_SUPPORTED` (`HTTP 403`).
   - Test Disconnect (`DELETE /api/v1/brokers/accounts/<id>/`) and Reconnect (`POST /api/v1/brokers/accounts/<id>/reconnect/`).

---

## 7. Expected Success and Failure Behavior

| Scenario | Backend Response / Behavior | Frontend Behavior |
|---|---|---|
| Missing/invalid server `ZERODHA_*` env | `400 BROKER_NOT_CONFIGURED` with sanitized setting name (never exposing secrets) | Connection blocked with actionable error; Zerodha shows configuration error/unconfigured state |
| User cancels at Kite login (`status=cancelled` / `action=cancel`) | Relay renders `CANCELLED` page (`200`), or callback logs `CALLBACK_FAILED` and returns `400 BROKER_AUTHORIZATION_FAILED` | Clean cancellation notice without creating an account |
| Invalid, expired, replayed, or concurrent duplicate `state` | Single atomic claim blocks concurrent replay; returns `400 INVALID_BROKER_STATE` (`cache` consumed once) | Displays state error and prompts user to restart flow |
| Organization mismatch or missing multi-org header | `403 BROKER_ORGANIZATION_MISMATCH` or fail-closed org selection error | Preserves active `X-Organization-ID`; rejects cross-tenant mutation |
| Client ID mismatch on reconnect | Reconnect rejects mismatched Zerodha `user_id` before overwriting account | Displays reconnect identity mismatch error |
| Shared `api_key` rate limit exceeded | Local pre-call `SharedApiKeyRateLimiter` or upstream HTTP `429` raises `429 BROKER_RATE_LIMITED` | Displays rate-limit retry message |
| Kite `TokenException` (`HTTP 403`) or past `06:00 IST` | Account transitions to `RECONNECT_REQUIRED`; sync blocked (`400 BROKER_RECONNECT_REQUIRED`) | UI surfaces `Reconnect Required` action |
| Any order/execution request targeting `ZERODHA` | Blocked pre-HTTP with `403 BROKER_TRADING_NOT_SUPPORTED` | No live trading button/action routed to Zerodha |

---

## 8. Security Precautions

- **Server-side secrets:** `ZERODHA_API_SECRET` and `SHA-256(api_key + request_token + api_secret)` exist only inside backend server memory during `POST /session/token`.
- **Encrypted persistence:** `access_token` is encrypted at rest using Fernet envelope encryption (`encrypt_value` / `ENCRYPTION_MASTER_KEY`), never returned by any serializer or API endpoint.
- **Error & log scrubbing:** `ZerodhaKiteClient._sanitize_error_message()` suppresses any upstream error text containing `api_key`, `api_secret`, `access_token`, `request_token`, `checksum`, or `authorization`, replacing it with a safe generic fallback before raising exceptions, and `logger.warning` logs only HTTP status/error type without secret values.
- **Relay privacy headers:** `/api/v1/brokers/callback/relay/` sets `Cache-Control: no-store, no-cache, must-revalidate, max-age=0`, `Referrer-Policy: no-referrer`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and a strict `Content-Security-Policy`, performs zero logging of URL tokens, and HTML-escapes all reflected parameters.
- **Atomic single-use OAuth state:** State tokens expire (`BROKER_AUTH_STATE_TTL_SECONDS`, default `600s`), bind `(user_id, organization_id, broker_id, reconnect_account_id)`, and are claimed atomically via `_claim_single_use_state`.
- **No trading boundary:** Zerodha adapter sets `orders=False`, `order_modify=False`, `order_cancel=False`, `position_convert=False`, `holdings_authorize=False`, `quotes=False`, `websocket=False`; execution/order services verify capabilities before adapter dispatch.

---

## 9. Mocked Verification vs. Real Broker Verification

| Verified in Automated Suite (Mocked HTTP / Mocked Cache & Channel) | Not Yet Verified Against Live Zerodha Servers |
|---|---|
| All 7 `ZERODHA_*` configuration validation checks & secret non-disclosure | Actual live `api_key` / `api_secret` pair in Kite Connect Developer Console |
| OAuth login URL construction, single-use state expiry, replay & concurrent duplicate prevention, org/user/broker mismatch rejection | Real Zerodha browser login + 2FA/TOTP + browser redirect to registered callback URL |
| SHA-256 checksum computation & `POST /session/token` parsing (`access_token` encryption + serializer exclusion) | Live Kite response schema quirks across real equity/F&O holdings and intraday/overnight positions |
| Concurrent cross-user rate limit (`SharedApiKeyRateLimiter` on `LocMemCache` threads + mocked Redis Lua `EVAL`) | Multi-process Gunicorn/Uvicorn + live Redis server concurrency under burst load |
| Relay HTML view (`/api/v1/brokers/callback/relay/`) security headers, XSS escaping, zero DB/HTTP calls | End-to-end Android CustomTabs (`MainActivity.kt`) & Windows/Web `url_launcher` handoff with live Kite session |
| Sync idempotency, partial account failure isolation, `TokenException` -> `RECONNECT_REQUIRED`, strict `403 BROKER_TRADING_NOT_SUPPORTED` | Live `06:00 IST` daily token rollover against Zerodha production servers |

---

## 10. Remaining Blockers Before Live Connection

1. **Developer Credentials:** Valid `ZERODHA_API_KEY` and `ZERODHA_API_SECRET` have not been populated in `Backend/.env` yet.
2. **Registered Redirect URL:** Kite Connect Developer Console app must register the exact `ZERODHA_REDIRECT_URL` configured in `Backend/.env`.
3. **Production Distributed Cache:** Ensure production deployments run with Redis enabled (`USE_REDIS=True` / `RedisCache`) so `SharedApiKeyRateLimiter` enforces `ZERODHA_RATE_LIMIT_RPS` across all worker processes.
4. **Live Handshake Validation:** Execute Section 6 at least once against a real Kite developer app to verify live payload fields (`GET /user/profile`, `GET /user/margins`, `GET /portfolio/holdings`, `GET /portfolio/positions`).
