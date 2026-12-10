# WiseInvestor Unified Multi-Broker Architecture

WiseInvestor separates broker-independent platform orchestration (**Common Broker Connection Engine**) from provider-specific protocols (**Independent Broker Adapters**).

```text
                    WiseInvestor Flutter App
                               │
                               ▼
                 Common REST API (/api/v1/brokers/, /portfolio/)
                               │
         ┌─────────────────────┼─────────────────────┐
         ▼                     ▼                     ▼
  Catalog & Config       Auth State &         Sync & Portfolio
  (Setup Schema,         Lifecycle Engine     Orchestrator
   Capabilities)         (Encrypted Tokens)   (Partial Failure Safe)
         │                     │                     │
         └─────────────────────┼─────────────────────┘
                               │
                               ▼
                      BrokerAdapterFactory
                               │
      ┌───────────┬────────────┼────────────┬───────────┐
      ▼           ▼            ▼            ▼           ▼
    MOCK       ZERODHA       UPSTOX      ANGELONE     DHAN
  (Active &    (Active &    (Planned/    (Planned/  (Planned/
   Simulated)  Read-Only)   Unreg.)      Unreg.)    Unreg.)
```

---

## 1. Common Broker Engine Responsibilities

Implemented once across `Backend/apps/brokers/`, `Backend/apps/analytics/services.py`, `Backend/apps/portfolio/`, `Backend/apps/executions/`, and `Frontend/lib/apps/user/`:

1. **Tenant-Aware Broker Catalog (`Broker`, `list_catalog_for_user`, `resolve_active_broker`):**
   - Merges global catalog entries (`organization=None`) with per-tenant overrides cleanly.
   - Reports runtime `adapter_ready` (adapter class registered), `is_configured` (server-side env credentials valid), `is_available_for_connection`, safe masked `setup_fields`, and intersected capability flags (`effective_capabilities`).
2. **State & Authentication Orchestration (`initiate_broker_connection`, `complete_broker_callback`):**
   - Single-use CSRF/binding `state` token cached with configurable TTL, bound to `user_id`, `broker_id`, `broker_code`, `organization_id`, `reconnect_account_id`, and optional `broker_client_id`.
   - Delegates URL formatting to `adapter_cls.build_authorization_url(...)`.
   - Enforces single-use state deletion, user match (`BROKER_STATE_MISMATCH`), broker match (`BROKER_CODE_MISMATCH`), organization match (`BROKER_ORGANIZATION_MISMATCH`), callback decline handling, and identity verification (`BROKER_IDENTITY_MISMATCH`).
3. **Credential Security (`UserBrokerAccount`, `common.utilities.encrypt_secret`):**
   - Envelope-encrypts access and refresh tokens via Fernet; exposes zero tokens, secrets, or server `configuration` blobs in API responses or logs.
4. **Account Lifecycle & Quotas:**
   - Enforces per-user plan quotas (`get_account_limit`), primary account promotion/reassignment, `PENDING` / `CONNECTED` / `RECONNECT_REQUIRED` / `DISCONNECTED` / `ERROR` transitions, and append-only `BrokerConnectionEvent` + `BrokerAuthSession` audit logs.
   - Automatically transitions expired timestamps and runtime `BrokerSessionExpiredError` exceptions to `RECONNECT_REQUIRED`.
5. **Common Sync & Execution Capability Guards:**
   - Unifies profile, funds/margin segments, holdings (updating `Instrument.isin` / `instrument_token` & `BrokerInstrument`), and `net` vs `day` position breakdowns without double-counting P&L.
   - Enforces `BrokerCapabilities.orders` before execution dispatch (`execute_recommendation`, `process_assisted_execution_orders`, `reconcile_execution`) and order cancellation (`BrokerOrderCancelView`).
6. **Multi-Tenant Isolation:**
   - Fail-closed organization resolution (`resolve_organization_scope`) supporting standalone users (`0` active orgs), implicit single-org users (`1` org), and strict `X-Organization-ID` isolation (`2+` orgs).
7. **Shared Flutter Client (`ApiBrokerConnectionRepository`, `BrokerConnectionsSection`, `BrokerAuthLauncher`):**
   - Dynamically renders provider rows, safe setup fields, capability badges (`Read-Only` vs `Orders`), OAuth dialog + callback parser, reconnect, disconnect, sync, limits, and organization header switching (`X-Organization-ID`) without per-broker UI rewrites.

---

## 2. Adapter Contract (`Backend/integrations/brokers/base.py`)

Every broker integration subclasses `BrokerAdapter` and communicates strictly through canonical DTOs (`BrokerAuthResult`, `BrokerCapabilities`, `BrokerProfileData`, `FundsData`, `PositionData`, `HoldingData`, `OrderRequest`, `OrderResponse`, `OrderBookEntry`, `TradeBookEntry`, `QuoteData`) and normalized domain exceptions (`Backend/integrations/brokers/exceptions.py`).

Required / hookable adapter contract methods:
- `@classmethod is_configured(cls, configuration=None) -> bool`
- `@classmethod get_capabilities(cls, configuration=None) -> BrokerCapabilities`
- `@classmethod build_authorization_url(cls, *, state, login_url="", configuration=None) -> str`
- `authenticate(self, user, credentials) -> BrokerAuthResult`
- `validate_session(self) -> bool`
- `invalidate_session(self) -> bool` (optional best-effort revoke on disconnect)
- `get_profile(self) -> BrokerProfileData`
- `get_funds(self) -> FundsData`
- `get_holdings(self) -> list[HoldingData]`
- `get_positions(self) -> list[PositionData]` & `get_positions_breakdown(self) -> dict[str, list[PositionData]]`
- `get_quotes`, `place_order`, `modify_order`, `cancel_order`, `get_order_book`, `get_trade_book`, `convert_position`, `authorize_holdings` (raise `BrokerOperationNotSupportedError` unless explicitly enabled in `BrokerCapabilities`)

---

## 3. Current Adapter Matrix

| Broker Code | Registered | Configured Without Secrets | Capabilities Enabled | Trading |
|---|---|---|---|---|
| `MOCK` | Yes (`MockBrokerAdapter`) | Always | Auth, Profile, Funds, Holdings, Positions, Quotes, Simulated Orders/Cancel | Sandbox Mock Only |
| `ZERODHA` | Yes (`ZerodhaBrokerAdapter`) | False unless env keys set | Auth, Profile, Funds, Holdings, Positions (`net`/`day`), Session Revoke | Disabled (`orders=False`) |
| `UPSTOX` | No (Catalog slot only) | False | None until implemented | Disabled |
| `ANGELONE` | No (Catalog slot only) | False | None until implemented | Disabled |
| `DHAN` | No (Catalog slot only) | False | None until implemented | Disabled |

---

## 4. Onboarding a Future Broker (Example: `UPSTOX`)

Adding a second real broker requires **zero changes** to the common connection engine (`apps/brokers/services.py`, `models.py`, `views.py`), execution guards, or Flutter screens:

1. **Configuration (`Backend/config/settings/base.py`, `.env.example`):**
   Add server-side env vars: `UPSTOX_API_KEY`, `UPSTOX_API_SECRET`, `UPSTOX_REDIRECT_URL`, `UPSTOX_TIMEOUT_SECONDS`.
2. **Protocol Client (`Backend/integrations/brokers/upstox_client.py`):**
   Implement HTTPS OAuth2 authorization code exchange (`POST /v2/login/authorization/token` with `code`, `client_id`, `client_secret`, `redirect_uri`, `grant_type="authorization_code"`) and Upstox REST endpoints mapped into common exceptions (`BrokerSessionExpiredError`, `BrokerRateLimitError`, `BrokerIntegrationError`).
3. **Adapter (`Backend/integrations/brokers/upstox.py`):**
   Subclass `BrokerAdapter`:
   - `broker_code = "UPSTOX"`
   - Override `is_configured()` checking `UPSTOX_API_KEY` + `UPSTOX_API_SECRET` + `UPSTOX_REDIRECT_URL`.
   - Override `get_capabilities()` returning `BrokerCapabilities(...)` with `orders=False` until compliance sign-off.
   - Override `build_authorization_url()` building `https://api.upstox.com/v2/login/authorization/dialog?response_type=code&client_id=...&redirect_uri=...&state=...`.
   - Implement `authenticate()` (consuming OAuth `code` passed via `request_token` or query param cleanly), `get_profile()`, `get_funds()`, `get_holdings()`, `get_positions_breakdown()`.
4. **Registration (`Backend/integrations/brokers/factory.py` & `Backend/apps/brokers/apps.py`):**
   - Register `"UPSTOX": UpstoxBrokerAdapter` in `BrokerAdapterFactory._registry`.
   - Enable `is_active: True` and accurate read-only capability flags on `DEFAULT_BROKER_CATALOG["UPSTOX"]`.
5. **Tests (`Backend/apps/brokers/tests_upstox.py`):**
   Add mocked unit + API tests verifying auth, token expiry, Upstox read-only sync, non-disclosure, no-trading guard, and multi-tenancy.

The Flutter app automatically picks up Upstox catalog metadata, setup fields, login URL, callback flow, read-only badges, manual sync, and organization headers without custom UI branches.
