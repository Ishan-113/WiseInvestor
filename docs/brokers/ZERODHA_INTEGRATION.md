# Zerodha Kite Connect v3 Integration Guide

**Scope:** Authentication and Read-Only Account Data (`ZERODHA`)  
**Safety Policy:** Strict read-only mode. Order placement, modification, cancellation, position conversion, and holdings authorization are permanently disabled for `ZERODHA`.

---

## 1. Module Layout

| Component | Responsibility | Path |
|---|---|---|
| Settings & Env Placeholders | Server-only Kite credentials and timeouts | `Backend/config/settings/base.py`, `Backend/.env.example` |
| HTTP Transport Client | HTTPS Kite v3 REST client, SHA-256 checksum, sanitized errors | `Backend/integrations/brokers/zerodha_client.py` |
| Broker Adapter | `ZerodhaBrokerAdapter`, capabilities, IST token expiry, DTO mapping, no-trading guards | `Backend/integrations/brokers/zerodha.py` |
| Adapter Registry | Registers `"ZERODHA"` in `BrokerAdapterFactory` | `Backend/integrations/brokers/factory.py` |
| Catalog & Lifecycle Engine | State binding, callback exchange, encryption, sync, tenant isolation | `Backend/apps/brokers/` |
| Portfolio Sync & Analytics | Holdings, `net`/`day` position storage, instrument metadata (`ISIN`, tokens) | `Backend/apps/analytics/services.py`, `Backend/apps/portfolio/views.py` |
| Trading Prohibition Guards | Blocks execution and cancel paths on read-only brokers | `Backend/apps/executions/services.py`, `Backend/apps/orders/views.py` |

---

## 2. Server-Side Configuration

Configure credentials strictly through backend environment variables (`Backend/.env`, never commit real values; blank placeholders exist in `Backend/.env.example`):

- `ZERODHA_API_KEY`: Kite Connect app API key
- `ZERODHA_API_SECRET`: Kite Connect app API secret (never sent to Flutter or serializers)
- `ZERODHA_REDIRECT_URL`: Registered Kite redirect URI (for developer console documentation/reference)
- `ZERODHA_API_BASE_URL`: Defaults to `https://api.kite.trade` (must be HTTPS)
- `ZERODHA_LOGIN_URL`: Defaults to `https://kite.zerodha.com/connect/login` (must be HTTPS)
- `ZERODHA_TIMEOUT_SECONDS`: Defaults to `10`

When `ZERODHA_API_KEY` or `ZERODHA_API_SECRET` is empty:
- `Broker.adapter_ready` is `True` (adapter is registered)
- `Broker.is_configured` is `False`
- `Broker.is_available_for_connection` is `False`
- `POST /api/v1/brokers/connect/` returns `400 BROKER_NOT_CONFIGURED` cleanly
- Flutter renders `Configuration Required` / `Setup Pending` without breaking MOCK or dashboard navigation.

### Developer Console Setup Required Before Live Testing
1. Create a Kite Connect app in the Zerodha Developer Console (`https://developers.kite.trade`).
2. Copy the issued `api_key` and `api_secret` into server environment variables (`Backend/.env`).
3. Register the callback `redirect_url` matching the deep-link or web callback handler capturing `request_token` and `state`.
4. Ensure global/tenant catalog entry `Broker(broker_code="ZERODHA")` has `is_active=True`.

---

## 3. Authentication Sequence

1. **Initiate (`POST /api/v1/brokers/connect/` or `/accounts/<id>/reconnect/`):**
   - Resolves fail-closed organization scope (`resolve_organization_scope`).
   - Enforces user subscription account allowance (`get_account_limit`).
   - Generates a single-use `state` token stored in cache (`600s` default TTL) binding `user_id`, `broker_id`, `broker_code`, `organization_id`, `reconnect_account_id`, and optional `broker_client_id`.
   - Delegates URL construction to `ZerodhaBrokerAdapter.build_authorization_url(...)`:
     ```text
     https://kite.zerodha.com/connect/login?v=3&api_key=<api_key>&redirect_params=state%3D<state>
     ```
2. **Callback Validation & Token Exchange (`GET` / `POST /api/v1/brokers/callback/`):**
   - Verifies single-use `state`, `user_id`, `broker_code` match (`BROKER_CODE_MISMATCH`), and `organization_id` match (`BROKER_ORGANIZATION_MISMATCH`).
   - Consumes `state` immediately via `cache.delete` before any external exchange.
   - Rejects declined/cancelled callbacks (`status=cancelled|error`, `action=cancel`) and missing `request_token` (`MISSING_REQUEST_TOKEN`) before HTTP calls.
   - Computes checksum: `SHA-256(api_key + request_token + api_secret)` and executes single server-to-server `POST https://api.kite.trade/session/token` (`X-Kite-Version: 3`, no automatic retry).
   - Validates returned `user_id` against linked reconnect target (`broker_client_id`) or explicitly supplied client ID (`BROKER_IDENTITY_MISMATCH`).
   - Encrypts `access_token` using Fernet (`UserBrokerAccount.set_encrypted_tokens`), sets `refresh_token=""`, computes next `06:00 AM IST` daily expiry converted to UTC (`compute_zerodha_token_expiry`), records non-secret `profile_metadata`, marks `CONNECTED`, creates `BrokerAuthSession`, and logs non-secret `BrokerConnectionEvent`s.

---

## 4. Token Lifecycle & Expiry Handling

- Kite Connect v3 does not provide refresh tokens; daily sessions flush in the morning reset window (`06:00 AM IST` boundary persisted on connect).
- `UserBrokerAccount.refresh_status()` transitions expired sessions to `RECONNECT_REQUIRED` (`BROKER_SESSION_EXPIRED`).
- Any runtime HTTP `401` or `403` with `error_type == "TokenException"` on `/user/profile`, `/user/margins`, `/portfolio/holdings`, or `/portfolio/positions` raises `BrokerSessionExpiredError`, causing `sync_broker_account`, `UserBrokerAccountFundsView`, and `PortfolioSyncView` to immediately mark the account `RECONNECT_REQUIRED`, expire `BrokerAuthSession` rows, and return `400 BROKER_RECONNECT_REQUIRED`.
- Disconnecting (`DELETE /api/v1/brokers/accounts/<id>/`) issues a best-effort `DELETE /session/token` revoke call and wipes encrypted tokens locally regardless of upstream response.

---

## 5. Read-Only Account Data & Synchronization

- **Profile (`GET /user/profile`):** Maps `user_id`, `user_name`, `user_shortname`, `email`, enabled `exchanges`, `products`, and non-secret `meta` without altering WiseInvestor `User` identity fields.
- **Funds / Margins (`GET /user/margins`):** Parses `equity` and `commodity` segments with `Decimal`, preserving `enabled`, `net`, `available` (`cash`, `opening_balance`, `live_balance`, `collateral`, `intraday_payin`, `adhoc_margin`), and `utilised` (`debits`, `exposure`, `span`, etc.) under `FundsData.segments` and `UserBrokerAccount.metadata["funds_summary"]`.
- **Holdings (`GET /portfolio/holdings`):** Maps `tradingsymbol`, `exchange`, `isin`, `instrument_token`, `quantity`, `t1_quantity`, `collateral_quantity`, `average_price`, `last_price`, and `pnl`; updates `Instrument.isin`, `Instrument.instrument_token`, active `BrokerInstrument`, and `Holding` upserts (`update_or_create` keyed by `(user_broker_account, instrument)` to avoid duplicates).
- **Positions (`GET /portfolio/positions`):**
  - Strictly distinguishes `net` (`position_scope="net"`) from `day` (`position_scope="day"`).
  - Canonical `net` positions upsert `Position` rows (`(user_broker_account, instrument, product_type)`) so `day` snapshots never overwrite `net` holdings or double-count consolidated portfolio P&L.
  - Both `net` and `day` arrays (with `overnight_quantity`, `instrument_token`, `multiplier`, `average_price`, `m2m`, `realized_pnl`, `unrealized_pnl`) are saved separately under `UserBrokerAccount.metadata["positions_breakdown"]` and surfaced in sync metrics (`net_positions_count` vs `day_positions_count`).
- **Sync Orchestration:**
  - Single-account sync (`POST /api/v1/brokers/accounts/<id>/sync/`) refreshes profile, funds, holdings, and net/day positions, persists DB records, updates sync timestamps, and logs `ACCOUNT_SYNCED` or `SYNC_FAILED`.
  - Multi-account sync (`POST /api/v1/portfolio/sync/`) honors `sync_enabled`, session expiry, tenant scoping, and isolates partial account failures into `failed_accounts` & `skipped_account_ids` without aborting healthy accounts.

---

## 6. Strict Trading Prohibition & Multi-Tenancy

- `ZerodhaBrokerAdapter.get_capabilities()` declares `orders=False`, `order_modify=False`, `order_cancel=False`, `position_convert=False`, `holdings_authorize=False`, and `quotes=False`.
- `BrokerSerializer` and `UserBrokerAccountSerializer` intersect persisted catalog flags with adapter capabilities so `supports_orders` and `capabilities.orders` remain `False` even if an existing catalog row had `supports_orders=True`.
- `execute_recommendation`, `process_assisted_execution_orders`, `reconcile_execution`, and `BrokerOrderCancelView` explicitly reject read-only accounts (`403 BROKER_TRADING_NOT_SUPPORTED`) before touching adapter trading methods.
- All adapter trading methods (`place_order`, `modify_order`, `cancel_order`, `get_order_book`, `get_trade_book`, `convert_position`, `authorize_holdings`) raise `BrokerOperationNotSupportedError` with zero HTTP traffic.
- Organization scoping (`resolve_organization_scope`), callback `state` org verification, standalone (`0` org), single-org auto resolution, and multi-org fail-closed rules (`ORGANIZATION_CONTEXT_REQUIRED`) remain enforced end-to-end.

---

## 7. Verification Scope & Remaining Limitations

- All automated tests mock `requests.Session.request`; no live Zerodha brokerage credentials, live redirects, or real Demat accounts were accessed during testing.
- Real developer-app end-to-end verification (redirect behavior across Web/Android deep-link targets, morning `06:00–07:30 IST` invalidation edge cases, commodity-disabled payloads) remains pending merchant developer credentials.
