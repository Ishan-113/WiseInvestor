# Broker rollout: Upstox, Angel One, Shoonya, and Dhan

Use the existing **Account → Brokers** screen. Upstox, Angel One and Shoonya use broker-hosted sign-in; WiseInvestor never asks for the broker password or TOTP. Dhan already uses its existing Dhan Client ID and broker-issued access token form.

Angel One and Shoonya show **Connect** even when their catalog entry is not ready.
A **Setup Required** badge means Connect opens a non-submitting guide, not a
broker session. When the backend is configured and the broker is enabled, the
same entry uses the existing hosted sign-in flow.

## Before enabling a broker

- [Upstox Business API](https://upstox.com/developer/api-documentation/api-usage-policy/#business-api-access): Upstox has paused new onboarding, including for portfolio apps. Use mocks unless WiseInvestor has existing authorization.
- [Angel One SmartAPI](https://smartapi.angelone.in/docs): use a broker-provisioned app and register the callback. The callback carries credentials in its URL; configure proxies and access logs to omit query strings on all broker callback routes.
- [Shoonya vendor OAuth](https://shoonya.com/api-documentation/vendors-partners): obtain the vendor app key, secret and registered callback through Shoonya. Do not substitute a personal API key or collect user passwords. Retain the broker-approved egress.
- [DhanHQ v2](https://dhanhq.co/docs/v2/): existing code stays unchanged. Test credentials in the intended account and observe the broker’s egress requirements before trading.

Enter the approved broker app’s settings from Backend/.env.example in a private server environment. Use each exact callback path:
- Upstox: /api/v1/brokers/callback/upstox/
- Angel One: /api/v1/brokers/callback/angelone/
- Shoonya: /api/v1/brokers/callback/shoonya/

Use HTTPS in production, a configured encryption key, and a shared Django cache across web workers. Authorization callbacks pass only an opaque receipt to Flutter; completion still requires the same authenticated user and organization. The broker sync retrieves private holdings, positions, and funds for that account, not a public market-data feed.

After approval and configuration, run `python manage.py broker_catalog_rollout UPSTOX` (or ANGELONE / SHOONYA) to inspect readiness; add `--apply` only when ready to enable connection and portfolio. It does not enable orders. Organization catalog rows are left untouched.

## First Shoonya connection test

1. Have Shoonya register the vendor application and the exact HTTPS callback on your chosen test or deployment host. Set its key, secret and callback in the private server environment as `SHOONYA_API_KEY`, `SHOONYA_API_SECRET` and `SHOONYA_REDIRECT_URL`. Leave `SHOONYA_APPROVED_ORDER_ACCOUNT_IDS` empty.
2. Run `python manage.py broker_catalog_rollout SHOONYA --settings=config.settings.dev` to check local readiness without changing the catalog. After approval, configuration and selection of the intended environment, apply the existing portfolio-only rollout.
3. Sign in on Shoonya's hosted page from **Account → Brokers**. Check funds, holdings and positions against the same broker account; do not place orders for this test. Do not paste a password, OTP, token or app secret into chat.
4. Shoonya's vendor guide links to the literal `text/plain` OAuth code exchange. Its [general API convention](https://www.shoonya.com/api-documentation/api-structure) describes bearer headers after login, but its [positions](https://shoonya.com/api-documentation/positions) and [holdings](https://shoonya.com/api-documentation/holdings) endpoint examples show `jKey`. The existing authenticated adapter retains `jKey`; confirm which format the issued vendor app expects before treating mock passing as live portfolio readiness. Do not automatically retry a request using a different credential transport.

## Local Shoonya personal API flow

Use this separate mode only for local development with a broker-authorized personal app and its registered redirect and IP. The vendor catalog and production mode remain unchanged. Confirm broker support for customer-provided credentials before a multi-user rollout.

From Backend: manage.py configure_shoonya_personal_catalog --organization <slug> --settings=config.settings.dev (dry run). Add --apply to expose Connect for this organization only. No migration, order activation or credentials are required to show the form. In Account → Connected Brokers, enter the Shoonya customer UID and the personal API app client ID and secret, open Shoonya-hosted sign-in, then paste just the one-time code from the registered redirect. The app key and secret are not stored by WiseInvestor; only the encrypted session is retained. Never send credentials in chat.

The personal flow uses the documented bearer-header transport. Check actual portfolio responses with an approved account before going live. Day limit order review is implemented, but actual order submission additionally requires an approved routed account, broker mapping, the catalog order flag, the server-operator personal_orders_enabled setting on that catalog row, and SHOONYA_APPROVED_ORDER_ACCOUNT_IDS. No automatic exits, GTT or AMO were added. Start with a mock and never use real market data in a mock trading workflow.


### Register the local personal callback first

In **Account & Settings → Connected Brokers → Shoonya → Connect**, use **Copy callback URL** before creating the personal API app. With the frontend running at `http://127.0.0.1:5173/`, the exact URL is `http://127.0.0.1:5173/shoonya-callback.html`. Keep the same origin and port after registration. Do not use the vendor callback. This return page is for a browser on the same computer; acceptance of HTTP loopback by the personal app portal must be confirmed before using real credentials. If the portal rejects the URL, stop rather than substituting a public relay. After hosted sign-in, copy only the one-time code into the original setup form. The page clears the callback parameters from the address bar and does not submit them automatically. The API server's actual sign-in and portfolio egress must be whitelisted separately from any order proxy.

Offline callback check (from Frontend): `node --test test/shoonya_callback.test.cjs`.

## Preparing local Shoonya NSE equity orders

From Backend, run `python manage.py import_shoonya_equity_mappings --organization <slug> --settings=config.settings.dev` to preview exact matches from the public NSE symbol master. Add `--apply` to create mappings for the current local trading date. Run it again on the date of the test. It adds only regular NSE equity mappings for the named local organization; it does not overwrite existing mappings, read account secrets, enable orders, or submit a trade.

Connect and sync the personal account first. In an interactive Backend terminal use `python manage.py configure_shoonya_proxy --account-id <id> --settings=config.settings.dev` to verify and enroll that specific account's assigned route. Order placement never falls back to a direct connection or to another broker account's enrollment. Before live activation, verify that route against the broker whitelist and confirm the account’s order transport and tagging requirements with Shoonya. Its general OAuth reference and individual order endpoint examples differ, so do not silently retry using a second credential format.

## Limit orders

Live orders are off for the new brokers by default. Production requires approved server egress, the catalog's order flag, a usable session, and an operator-approved account ID in the matching server allowlist. The code does not reuse Zerodha’s proxy credentials. Load and verify current provider-native instrument mappings before any enablement. No mapping means no order, not a fallback to another broker’s token.

These adapters implement single-leg provider limit requests within the existing confirmed recommendation workflow, with order and trade-book reads. They do not implement native market orders or modify/cancel for these three brokers. A broker acknowledgment is pending, not filled. If a request times out or an acknowledgment cannot be saved, WiseInvestor records the pending attempt and does not resend it. Check the broker’s own order book before trying anything again.

No automated test talks to a live broker or sends a real order.

## Local Angel One personal sign-in

The local organization pilot uses the user's own SmartAPI app key and the documented one-time 2FA login. The personal PIN + TOTP request does not use a Publisher callback. If SmartAPI asks for a Redirect URL during local app registration, Angel One recommends http://127.0.0.1 in its SmartAPI key setup guide. Do not reuse that value for a hosted Publisher integration. In Backend run `python manage.py configure_angelone_personal_catalog --organization <slug> --settings=config.settings.dev`; append `--apply` to expose the form for that organization only.

The backend requires real SmartAPI network header values (`ANGELONE_CLIENT_LOCAL_IP`, `ANGELONE_CLIENT_PUBLIC_IP`, `ANGELONE_MAC_ADDRESS`). Do not use fake values or assume the assigned order IP is already used by this sign-in path. Verify the app type and broker-accepted network before testing against a real account. The four-digit PIN and current six-digit code are processed only for sign-in and never persisted. Only the required app key and session are stored encrypted; refresh/feed tokens and the reusable authenticator setup secret are not retained. Sign in again after expiry.

This mode is loopback-only and dev-only, with account identity verified against Angel One. It is not a customer rollout and does not allow order submission. Review broker authorization, instrument mappings and verified routing separately before implementing live orders for this mode.
