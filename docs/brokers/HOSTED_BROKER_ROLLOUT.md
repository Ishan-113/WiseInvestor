# Broker rollout: Upstox, Angel One, Shoonya, and Dhan

Use the existing **Account → Brokers** screen. Upstox, Angel One and Shoonya use broker-hosted sign-in; WiseInvestor never asks for the broker password or TOTP. Dhan already uses its existing Dhan Client ID and broker-issued access token form.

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

## Limit orders

Live orders are off for the new brokers by default. Production requires approved server egress, the catalog's order flag, a usable session, and an operator-approved account ID in the matching server allowlist. The code does not reuse Zerodha’s proxy credentials. Load and verify current provider-native instrument mappings before any enablement. No mapping means no order, not a fallback to another broker’s token.

These adapters implement single-leg provider limit requests within the existing confirmed recommendation workflow, with order and trade-book reads. They do not implement native market orders or modify/cancel for these three brokers. A broker acknowledgment is pending, not filled. If a request times out or an acknowledgment cannot be saved, WiseInvestor records the pending attempt and does not resend it. Check the broker’s own order book before trying anything again.

No automated test talks to a live broker or sends a real order.
