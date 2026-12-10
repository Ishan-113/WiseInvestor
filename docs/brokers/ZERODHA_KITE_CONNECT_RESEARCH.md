# Zerodha Kite Connect v3 — Official Specification & WiseInvestor Compatibility Research

**Research Date:** 2026-12-10  
**Scope:** Authentication and Read-Only Account Data (`ZERODHA`, Kite Connect v3). No live order placement, modification, cancellation, position conversion, or holdings authorization.

---

## 1. Official Documentation References

Classification: **Officially documented**

| Resource | Purpose | URL |
|---|---|---|
| Kite Connect v3 Overview | API versioning (`X-Kite-Version: 3`), JSON envelopes, rate limits | https://kite.trade/docs/connect/v3/ |
| User & Session APIs | Login flow, `POST /session/token`, `DELETE /session/token`, `/user/profile`, `/user/margins` | https://kite.trade/docs/connect/v3/user/ |
| Portfolio APIs | `GET /portfolio/holdings`, `GET /portfolio/positions` (`net` and `day`) | https://kite.trade/docs/connect/v3/portfolio/ |
| Orders APIs (Reference / Excluded Scope) | Order endpoints verified solely to enforce read-only exclusion | https://kite.trade/docs/connect/v3/orders/ |
| Apps & Developer Console | App `api_key`, `api_secret`, `redirect_url`, server-side secret handling | https://kite.trade/docs/connect/v3/apps/ |
| Agent Setup Reference | Setup guidance and client integration notes | https://kite.trade/docs/connect/v3/agent-setup/ |
| Exceptions & Error Format | Error response structure and exception classes (`TokenException`, `InputException`, etc.) | https://kite.trade/docs/connect/v3/exceptions/ |

---

## 2. Authentication Sequence

Classification: **Officially documented** (external Kite flow) / **Verified in WiseInvestor source** (internal callback/state flow)

```text
WiseInvestor User / Flutter
   │  1. POST /api/v1/brokers/connect/  {broker_code: "ZERODHA"}
   ▼
WiseInvestor Backend (Common Engine + Zerodha Adapter)
   │  2. Create single-use cache state token (bound to user_id, org_id, broker_id, reconnect_id)
   │  3. Generate login URL:
   │     https://kite.zerodha.com/connect/login?v=3&api_key=<KEY>&redirect_params=state%3D<STATE>
   ▼
User Browser -> Kite Connect Login + 2FA
   │  4. Kite redirects browser to registered redirect_url:
   │     <redirect_url>?action=login&type=login&status=success&request_token=<REQ>&state=<STATE>
   ▼
WiseInvestor Frontend / Deep-link Callback Handler -> WiseInvestor Backend
   │  5. GET/POST /api/v1/brokers/callback/?state=<STATE>&request_token=<REQ>&broker_code=ZERODHA
   │  6. Backend validates user, organization, broker_code, single-use state
   │  7. Backend computes checksum = SHA-256(api_key + request_token + api_secret)
   │  8. Server-to-server POST https://api.kite.trade/session/token
   ▼
Kite Connect API -> WiseInvestor Backend
   │  9. Validate envelope (status=="success"), user_id identity, extract access_token
   │ 10. Encrypt access_token with Fernet envelope encryption; persist UserBrokerAccount & audit event
```

### Login URL Construction
- **Base URL (Officially documented):** `https://kite.zerodha.com/connect/login?v=3&api_key=<api_key>`
- **Passing Application State (Officially documented):** Optional `redirect_params` query parameter containing URL-encoded query parameters (e.g., `redirect_params=state%3D<state_token>`). Kite unpacks parameters from `redirect_params` back onto the registered redirect URL alongside `request_token`, `action`, `type`, and `status`.

---

## 3. Callback & Checksum Details

Classification: **Officially documented**

### Redirect Callback Query Parameters
Successful login redirect:
```text
<redirect_url>?action=login&type=login&status=success&request_token=<request_token>[&<unpacked redirect_params>]
```
- `request_token`: Single-use short-lived authorization token (valid for only a couple of minutes).
- `status`: `"success"` on authorization completion; failures/cancellations return non-success status (`error` / `cancelled`) or omit `request_token`.
- `action` / `type`: `"login"` (or `"cancel"` when cancelled by user).

### Token Exchange Endpoint (`POST /session/token`)
- **Endpoint:** `POST https://api.kite.trade/session/token`
- **Required Headers:**
  - `X-Kite-Version: 3`
  - `Content-Type: application/x-www-form-urlencoded`
- **Form Parameters:**
  - `api_key`: Registered Kite Connect app API key
  - `request_token`: One-time request token received on redirect
  - `checksum`: Lowercase hexadecimal SHA-256 digest of concatenated strings `api_key + request_token + api_secret`
- **Documented Response Envelope (`200 OK`):**
```json
{
  "status": "success",
  "data": {
    "user_type": "individual",
    "email": "user@example.com",
    "user_name": "Full Name",
    "user_shortname": "Short",
    "broker": "ZERODHA",
    "exchanges": ["NSE", "NFO", "BFO", "CDS", "BSE", "BCD", "MCX"],
    "products": ["NRML", "MIS", "CNC", "CO", "BO"],
    "order_types": ["MARKET", "LIMIT", "SL", "SL-M"],
    "user_id": "AB1234",
    "api_key": "xxx",
    "access_token": "XXXXXX",
    "public_token": "XXXXXXXX",
    "enctoken": "XXXXXX",
    "refresh_token": "",
    "silo": "",
    "login_time": "2021-01-01 16:15:14"
  }
}
```
- **Subsequent Request Authentication:** Every authenticated REST call sends:
  - `Authorization: token <api_key>:<access_token>`
  - `X-Kite-Version: 3`

---

## 4. Token Lifecycle

Classification: **Officially documented**

- **No Refresh Token:** Kite Connect v3 returns `"refresh_token": ""`. Kite Connect does **not** issue OAuth refresh tokens for silent background renewal. Any manual login session requires browser interactive re-authentication + 2FA.
- **Daily Expiry Window:** Access tokens are single-day credentials flushed automatically by Zerodha each morning:
  - Commonly documented baseline: **06:00 AM IST** the following calendar morning (or morning maintenance flush window up to ~07:30 AM IST in Kite operational advisories).
  - Recommended safety handling in WiseInvestor: persist conservative `token_expiry` at the next `06:00 AM IST` boundary after session creation (converted to UTC for `DateTimeField`), **and** treat any runtime HTTP `403` / `TokenException` as immediate session invalidation (`RECONNECT_REQUIRED`), because manual Kite Web logout or another conflicting login invalidates the token immediately.
- **Explicit Session Invalidation:** `DELETE https://api.kite.trade/session/token?api_key=<api_key>&access_token=<access_token>` (or equivalent authorized delete) invalidates the active session.

---

## 5. Read-Only API Specifications

Classification: **Officially documented**

All endpoints return HTTP `200 OK` with envelope `{"status": "success", "data": ...}` and require `X-Kite-Version: 3` and `Authorization: token <api_key>:<access_token>`.

### 5.1 User Profile — `GET /user/profile`
- **Response `data` fields:**
  - `user_id` (`str`): Zerodha client ID (e.g., `"AB1234"`)
  - `user_name` (`str`): Full legal/account name
  - `user_shortname` (`str`): Display short name
  - `email` (`str`): Registered email
  - `user_type` (`str`): Account type (e.g., `"individual"`)
  - `broker` (`str`): `"ZERODHA"`
  - `exchanges` (`list[str]`): Enabled exchanges (`["NSE", "BSE", "NFO", ...]`)
  - `products` (`list[str]`): Enabled product codes (`["CNC", "MIS", "NRML", ...]`)
  - `order_types` (`list[str]`): Broker-supported order types (`["MARKET", "LIMIT", "SL", "SL-M"]`)
  - `avatar_url` (`str | null`)
  - `meta` (`dict | null`): e.g., `{"demat_consent": "physical"}`

### 5.2 Funds & Margins — `GET /user/margins` (and `GET /user/margins/:segment`)
- **Response `data` structure:** Keyed by segment (`"equity"`, `"commodity"`):
  - `enabled` (`bool`): Whether segment is enabled for the account
  - `net` (`float`): Net available margin across segment (`net` balance)
  - `available` (`dict`):
    - `adhoc_margin` (`float`)
    - `cash` (`float`): Available cash balance
    - `opening_balance` (`float`)
    - `live_balance` (`float`): Live cash balance accounting for day activity
    - `collateral` (`float`): Liquid + stock collateral available
    - `intraday_payin` (`float`): Same-day pay-in credited
  - `utilised` (`dict`):
    - `debits` (`float`): Total margin debits / utilised margin
    - `exposure` (`float`)
    - `m2m_realised` (`float`)
    - `m2m_unrealised` (`float`)
    - `option_premium` (`float`)
    - `payout` (`float`)
    - `span` (`float`)
    - `holding_sales` (`float`)
    - `turnover` (`float`)
    - `liquid_collateral` (`float`)
    - `stock_collateral` (`float`)
    - `delivery` (`float`)
- **Monetary Handling:** JSON floats must be parsed into Python `Decimal` via `Decimal(str(val))` (note floating-point noise in official Kite examples like `99725.05000000002`). Segment distinction (`equity` vs `commodity`) and `available` vs `utilised` must not be blurred. Missing/disabled segments must not be fabricated.

### 5.3 Holdings — `GET /portfolio/holdings`
- **Response `data`:** `list[dict]`, each item describing long-term Demat / T+1 equity holdings:
  - `tradingsymbol` (`str`): Symbol on exchange
  - `exchange` (`str`): `"NSE"`, `"BSE"`, etc.
  - `instrument_token` (`int`): Numeric Kite instrument identifier
  - `isin` (`str`): 12-character ISIN
  - `product` (`str`): Typically `"CNC"`
  - `price` (`float`): Authorization/reference price (may be `0`)
  - `quantity` (`int`): Realised settled quantity in Demat
  - `t1_quantity` (`int`): T+1 unsettled bought quantity
  - `realised_quantity` (`int`)
  - `opening_quantity` (`int`)
  - `short_quantity` (`int`)
  - `collateral_quantity` (`int`)
  - `collateral_type` (`str`)
  - `authorised_quantity` (`int`), `authorised_date` (`str`), `authorisation` (`dict`)
  - `discrepancy` (`bool`)
  - `average_price` (`float`): Cost basis per share
  - `last_price` (`float`): Latest traded price
  - `close_price` (`float`): Previous close
  - `pnl` (`float`): Profit & loss reported by Kite
  - `day_change` (`float`), `day_change_percentage` (`float`)

### 5.4 Positions — `GET /portfolio/positions`
- **Response `data`:** `{"net": list[dict], "day": list[dict]}`
  - **`net`**: Current net open/closed position portfolio (incorporating carried-forward overnight + today's trades).
  - **`day`**: Snapshot of today's trading activity only.
  - **`net` and `day` MUST NOT be treated as equivalent** and MUST NOT be double-counted in consolidated portfolio P&L.
- **Per-Position Fields:**
  - `tradingsymbol` (`str`), `exchange` (`str`), `instrument_token` (`int`), `product` (`str`: `NRML`/`MIS`/`CNC`)
  - `quantity` (`int`): Net quantity (signed: positive long, negative short, `0` closed)
  - `overnight_quantity` (`int`): Quantity carried overnight
  - `multiplier` (`int | float`): Instrument quantity multiplier
  - `average_price` (`float`), `close_price` (`float`), `last_price` (`float`), `value` (`float`)
  - `pnl` (`float`), `m2m` (`float`), `unrealised` (`float`), `realised` (`float`)
  - `buy_quantity` (`int`), `buy_price` (`float`), `buy_value` (`float`), `buy_m2m` (`float`)
  - `sell_quantity` (`int`), `sell_price` (`float`), `sell_value` (`float`), `sell_m2m` (`float`)
  - `day_buy_quantity`, `day_buy_price`, `day_buy_value`, `day_sell_quantity`, `day_sell_price`, `day_sell_value`

### 5.5 Documented Rate Limits
- General / Portfolio / Margins / Profile / Session endpoints: **10 requests/second**.
- Historical candle data: **3 requests/second**.
- Market quotes: **1 request/second**.
- Exceeding limits returns HTTP `429 Too Many Requests`.

---

## 6. Field Mappings (Zerodha -> WiseInvestor)

Classification: **Verified in WiseInvestor source** + **Officially documented**

| Concept | Zerodha Field(s) | WiseInvestor Destination | Notes |
|---|---|---|---|
| Client Identity | `user_id` | `UserBrokerAccount.broker_client_id`, `BrokerProfileData.client_id` | Used to prevent identity mismatch on reconnect/connect |
| Profile Metadata | `user_name`, `user_shortname`, `email`, `user_type`, `broker`, `exchanges`, `products`, `order_types`, `meta` | `BrokerProfileData`, `UserBrokerAccount.metadata["profile"]` (non-secret) | Never overwrites WiseInvestor `User` fields |
| Token & Expiry | `access_token`, next morning `06:00 IST` | `UserBrokerAccount.access_token_encrypted`, `UserBrokerAccount.token_expiry` | Never returned to Flutter; refresh token left empty |
| Funds / Margins | `equity` & `commodity` (`enabled`, `net`, `available.*`, `utilised.*`) | `FundsData` (`available_cash`, `utilized_margin`, `total_balance`, `collateral`, `segments`), `UserBrokerAccount.metadata["funds_segments"]` | Preserves segment breakdown & `Decimal` accuracy without double-counting |
| Holdings | `tradingsymbol`, `exchange`, `instrument_token`, `isin`, `quantity`, `t1_quantity`, `collateral_quantity`, `average_price`, `last_price`, `pnl`, `product` | `HoldingData`, `Instrument` (`isin`, `instrument_token`), `BrokerInstrument`, `Holding` | Uses `Decimal`; upserted by `(user_broker_account, instrument)` |
| Positions (`net` & `day`) | `tradingsymbol`, `exchange`, `instrument_token`, `product`, `quantity`, `overnight_quantity`, `average_price`, `buy_price`, `sell_price`, `last_price`, `realised`, `unrealised`, `pnl`, `m2m`, `multiplier` | `PositionData` (`position_scope="net"\|"day"`), `Position` (canonical `net`), `UserBrokerAccount.metadata["positions_summary"]` (`net` vs `day` separated) | Prevents `day` from overwriting `net` or double-counting consolidated P&L |

---

## 7. Error Handling Specification

Classification: **Officially documented**

### Kite Error Envelope
```json
{
  "status": "error",
  "message": "Incorrect `api_key` or `access_token`.",
  "data": null,
  "error_type": "TokenException"
}
```

### Error Classification Mapping
| Kite Response / Failure | HTTP Status | Kite `error_type` | WiseInvestor Mapping | Account State Transition |
|---|---|---|---|---|
| Invalid/expired/revoked access token | `403` | `TokenException` | `BrokerSessionExpiredError` -> `400 BROKER_RECONNECT_REQUIRED` | Transition `CONNECTED` -> `RECONNECT_REQUIRED`, expire `BrokerAuthSession` |
| Unauthorized scope / app tier | `403` | `PermissionException` | `BrokerIntegrationError` (`BROKER_PERMISSION_DENIED`) | No change (log sync/operation failure) |
| Bad input / invalid request_token / checksum | `400` / `403` | `InputException` | `BrokerIntegrationError` (`BROKER_AUTHENTICATION_FAILED` / `BROKER_INVALID_INPUT`) | `CALLBACK_FAILED` / `SYNC_FAILED` event |
| Throttled requests | `429` | Rate Limit | `BrokerRateLimitError` (`RATE_LIMIT_EXCEEDED` / `BROKER_RATE_LIMITED`) | Safe error status, no runaway retry |
| Broker OMS communication error | `502` / `503` / `504` | `NetworkException` / `DataException` / `GeneralException` | `BrokerIntegrationError` | Safe `last_sync_error` + `SYNC_FAILED` |
| Transport timeout / connection error / invalid JSON | - | Network / Parse | `BrokerIntegrationError` | Safe message, never logs secrets |

---

## 8. Security Requirements

Classification: **Verified in WiseInvestor source** & **Officially documented**

1. **Server-Side Secret Custody:** `ZERODHA_API_SECRET` and checksum computation remain strictly on the Django backend (`config.settings` / env). Never persisted in Flutter, logs, audit details, or catalog `setup_fields` default values.
2. **Encrypted Token Storage:** `access_token` is stored exclusively inside `UserBrokerAccount.access_token_encrypted` via Fernet envelope encryption and excluded from every serializer (`UserBrokerAccountSerializer`, `BrokerConnectionEventSerializer`, `BrokerAuthSessionSerializer`).
3. **Single-Use State Binding:** Initiation generates `secrets.token_urlsafe(32)` cached with TTL binding `user_id`, `broker_id`, `broker_code`, `organization_id`, `reconnect_account_id`, and `broker_client_id`, consumed on first callback attempt (`cache.delete`).
4. **No Automatic Unsafe Retries:** `POST /session/token` uses strict HTTPS (`requests.Session` / `requests.post` with connect+read timeout) and never auto-retries on failure.
5. **Strict Read-Only Trading Exclusion:** Order placement, modification, cancellation, position conversion, and holdings authorization are disabled both in adapter capabilities (`BrokerCapabilities.orders = False`, DB `supports_orders = False`) and execution/order service pre-guards.
6. **Sanitized Logging & Errors:** Logs and audit trails record only exception types, HTTP status codes, safe domain codes, and counts — never `api_secret`, `request_token`, `access_token`, `checksum`, or `Authorization` headers.

---

## 9. Unknowns Requiring Developer-Account Verification

Classification: **Not verified without real broker credentials**

1. **Exact Morning Flush Timestamp Behavior:** Live verification of exact server-side invalidation time (`06:00 AM` vs `07:30 AM IST`) on holidays and weekends for connected Zerodha accounts.
2. **Redirect URL & `redirect_params` Unpacking:** End-to-end verification in a registered Kite Connect Developer App confirming exact preservation of WiseInvestor's `state` query parameter inside `redirect_params` across mobile deep links (`wiseinvestor://broker-callback`) and web redirect URLs.
3. **Production Holdings / Positions Edge Cases:** Multi-exchange / T+1 / pledged collateral (`collateral_quantity`, `t1_quantity`) and partial-day closed F&O multipliers (`multiplier != 1`) in a real funded Zerodha account.
4. **Disabled Segment Payloads:** Live payload structure when a user's Commodity or Equity segment has `enabled: false` or `data.commodity` is omitted by `/user/margins`.

---

## 10. Compatibility Matrix with Current WiseInvestor Architecture

Classification: **Verified in WiseInvestor source**

| Requirement | Existing Implementation (`F:\WiseInvestor`) | Gap Identified | Proposed Change |
|---|---|---|---|
| **Adapter interface** | `BrokerAdapter` in `Backend/integrations/brokers/base.py` defines abstract `authenticate`, `get_profile`, `get_funds`, `get_quotes`, `get_positions`, `get_holdings`, `place_order`, `modify_order`, `cancel_order`, `get_order_book`, `get_trade_book` | No canonical `BrokerCapabilities` declaration, no `is_configured()`, no `build_authorization_url()` hook, no `validate_session()` / `invalidate_session()` / unsupported-mutation helpers, `PositionData`/`HoldingData`/`FundsData` lack `position_scope`, `isin`, `instrument_token`, `segments` | Extend `base.py` cleanly with `BrokerCapabilities`, optional adapter hooks (`is_configured`, `build_authorization_url`, `validate_session`, `get_positions_breakdown`), normalized exceptions (`BrokerSessionExpiredError`, `BrokerOperationNotSupportedError`, `BrokerConfigurationError`, `BrokerRateLimitError`), and backward-compatible DTO fields |
| **Adapter registry** | `BrokerAdapterFactory` in `Backend/integrations/brokers/factory.py` registers only `{"MOCK": MockBrokerAdapter}` | `"ZERODHA"` adapter not implemented or registered | Implement `ZerodhaBrokerAdapter` in `integrations/brokers/zerodha.py` + `zerodha_client.py` and register `"ZERODHA"` in `BrokerAdapterFactory` |
| **API key configuration** | `Backend/config/settings/base.py` & `.env.example` lack `ZERODHA_*` env settings; `Broker.configuration` holds generic dict | No server-side `ZERODHA_API_KEY`, `ZERODHA_API_SECRET`, `ZERODHA_REDIRECT_URL`, `ZERODHA_TIMEOUT_SECONDS` settings or config validation | Add `ZERODHA_*` settings in `base.py`, blank placeholders in `Backend/.env.example`, and `ZerodhaBrokerAdapter.is_configured()` |
| **API secret protection** | `BrokerSerializer` omits `configuration`; `Broker.get_setup_schema()` masks sensitive defaults | Ensure Zerodha `api_key` / `api_secret` live in server config only and are never returned via catalog, initiate, callback, or logs | Keep `ZERODHA` setup fields limited to `account_alias` & optional `broker_client_id`; validate server-side env config cleanly without leaking values |
| **Login URL** | `brokers/services.py:_build_authorization_url()` blindly appends `?state=...` to `broker.login_url` | Zerodha requires `v=3`, `api_key=...`, and `redirect_params=state%3D...` rather than bare `?state=` | Delegate URL building from `_build_authorization_url()` to `adapter_cls.build_authorization_url(broker=broker, state=state)` |
| **Callback validation** | `complete_broker_callback()` enforces single-use `state`, `user`, `org` | Silently overwrites mismatched `broker_code`, substitutes `"sandbox_request_token"` on empty `request_token`, does not validate callback failure `status`/`action` or identity mismatch on reconnect | Enforce strict `broker_code` state match (`BROKER_CODE_MISMATCH`), callback status validation, `identity` check vs reconnect/hinted `client_id`, and keep sandbox fallback strictly inside `MockBrokerAdapter` |
| **Token exchange** | `complete_broker_callback()` calls `adapter.authenticate(user, {...})` | No Kite `/session/token` SHA-256 checksum exchange or envelope validation | Implement server-side `POST /session/token` in `zerodha_client.py` & `ZerodhaBrokerAdapter.authenticate()` |
| **Encrypted token storage** | `UserBrokerAccount.mark_connected()` & `encrypt_secret()` encrypt tokens cleanly | Already strong; reused as-is | Reuse `mark_connected()`, `BrokerAuthSession`, and `BrokerConnectionEvent` without changes |
| **Profile retrieval** | `sync_broker_account()` calls `adapter.get_profile()`, `MockBrokerAdapter` returns `BrokerProfileData` | Not persisted to `UserBrokerAccount.metadata`, nor implemented for Kite `/user/profile` | Implement `ZerodhaBrokerAdapter.get_profile()` and store non-secret profile summary in `UserBrokerAccount.metadata` |
| **Funds retrieval** | `UserBrokerAccountFundsView` & `sync_broker_account()` call `adapter.get_funds()` | `FundsData` lacks structured `segments` (`equity`/`commodity` `available`/`utilised`); session expiry on fetch didn't mark `RECONNECT_REQUIRED` | Add optional `segments` dict to `FundsData`, implement Kite `/user/margins` parsing with `Decimal`, surface `segments` safely in responses, and map `BrokerSessionExpiredError` -> `RECONNECT_REQUIRED` |
| **Holdings retrieval** | `sync_broker_account_portfolio()` stores `Holding` via `HoldingData` | Does not map Kite fields (`isin`, `t1_quantity`, `collateral_quantity`, `instrument_token`) onto `HoldingData`/`Instrument`/`BrokerInstrument` | Implement Kite `/portfolio/holdings`, add optional fields to `HoldingData`, populate `Instrument.isin` / `instrument_token` & `BrokerInstrument` |
| **Positions retrieval** | `Position` keyed by `(user_broker_account, instrument, product_type)` with `net_quantity` | Does not fetch Kite `/portfolio/positions` or distinguish `net` vs `day` without collision/double-counting | Fetch both `net` and `day` cleanly; store canonical `net` in `Position` table (avoiding double-count/overwrite), distinguish `net` vs `day` via `position_scope`, `overnight_quantity`, `instrument_token`, and separate metadata summary |
| **Expiry / reconnect** | `UserBrokerAccount.refresh_status()` marks `RECONNECT_REQUIRED` when `token_expiry <= now`; reconnect endpoint preserves account | Zerodha daily expiry rule (6 AM IST next day) & runtime `TokenException` -> `RECONNECT_REQUIRED` not implemented | Compute next `06:00 AM IST` expiry on Kite connect, add `validate_session()` hook, and transition `RECONNECT_REQUIRED` automatically on `BrokerSessionExpiredError` |
| **Sync orchestration** | `brokers.services.sync_broker_account` (account sync) & `portfolio.views.PortfolioSyncView` -> `analytics.services.sync_broker_account_portfolio` (portfolio sync) are slightly disconnected | Single-account sync did not persist DB holdings/positions; multi-account portfolio sync did not isolate partial failures or handle `TokenException` gracefully | Unify portfolio persistence across both sync entry points, keep `sync_enabled`/ownership/org checks, isolate partial multi-account failures, and preserve `MOCK` |
| **Multi-tenant isolation** | Verified fail-closed `resolve_organization_scope()`, callback org check, account/portfolio/execution/order tenant filtering | Must verify no new Zerodha path bypasses tenant/org checks | Reuse existing `resolve_organization_scope`, `_organization_scope_q`, `_account_relation_q`, and callback org validation |
| **Trading capability protection** | `Broker.supports_orders` exists in model/serializer; `ZERODHA` defaulted to `supports_orders=True` in seed; `execute_recommendation` & `BrokerOrderCancelView` don't check `supports_orders` or `adapter.get_capabilities().orders` | `execute_recommendation` / `process_assisted_execution_orders` / `reconcile_execution` / `BrokerOrderCancelView` would attempt trading on a read-only broker | Set `ZERODHA` `supports_orders=False` (and `quotes=False`, `websocket=False`), enforce `BrokerCapabilities.orders` in backend serializer + execution/order views & services, and raise `BrokerOperationNotSupportedError` inside all `ZerodhaBrokerAdapter` trading methods |
