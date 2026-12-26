# Broker order readiness — 26 December 2026 (IST)

A Connect button does not activate order placement. This check concerns the existing multi-tenant WiseInvestor app. Do not substitute an individual API pilot for permission to distribute a trading platform. Users personally confirm every actual buy or sell. No provider calls were made during the fixture tests.

| Broker | Code readiness | Outstanding go-live requirement |
| --- | --- | --- |
| Shoonya | `ShoonyaFeatures` has guarded day-limit placement plus order/trade book parsing. Personal pilot separate. | Approved vendor integration, correct app key/callback, broker-authorized account and verified registered order egress. |
| Angel One | `AngelOneOrders` has day-limit transport and order/trade parsing; personal pilot deliberately does not submit orders. | Platform approval, verified account-specific egress and appropriate SmartAPI app/permissions. Do not equate network header values with actual source-IP routing. |
| Groww | Personal portfolio adapter plus new `groww_order_contract.py` for regular CASH limits, response acknowledgments and scoped fill reconciliation. No dispatch route added. | Confirm platform eligibility, static IP and account entitlement, integrate authorized transport and verified mapping; implement paginated reconciliation, cancellation, durable unknown-status handling and user-confirmed dispatch. |
| AliceBlue | Individual ANT OAuth portfolio pilot; offline order contract covers limit request, acknowledgment, partial fills, rejection and cancellation states. | Approved ANT vendor app, verified account route, reviewed transport and full reconciliation. Broker-hosted HTML5 order button is a possible authorized alternative once an appropriate app code is obtained. |
| Upstox | Hosted OAuth + guarded order transport exists. Separate personal local OAuth flow is read-only and membership-scoped. | Approved Business API configuration and actual verified registered order source IP. Official new Business API onboarding is paused; do not bypass it with customer personal credentials. |

The account-specific route, verified broker authorization and consent must be checked at dispatch. Never retry an uncertain submission without reconciling its broker order reference, and never infer a fill from an acknowledgment. No new live capability flag, credential, route enrollment, or order was created.

## Official sources checked 26 December

- [Shoonya vendor integration](https://shoonya.com/api-documentation/vendors-partners) and [order API](https://shoonya.com/api-documentation/place-order).
- [Angel One SmartAPI orders and IP validation](https://smartapi.angelone.in/docs/Orders).
- [Groww orders](https://groww.in/trade-api/docs/curl/orders), [status and product enums](https://groww.in/trade-api/docs/curl/annexures), and [registered static IP guidance](https://groww.in/blog/static-ip-api-trading-setup).
- [AliceBlue vendor approval](https://ant.aliceblueonline.com/productdocumentation/Vendors/), [order API](https://ant.aliceblueonline.com/productdocumentation/orders%20Management/), [hosted button](https://ant.aliceblueonline.com/productdocumentation/HTML%205%20Button/).
- [Upstox usage policy](https://upstox.com/developer/api-documentation/api-usage-policy/) and [OAuth flow](https://upstox.com/developer/api-documentation/authentication/).

## Verification

Run from Backend using config.settings.test: `python manage.py test apps.brokers.test_groww_order_contract apps.brokers.test_aliceblue_order_contract apps.brokers.test_hosted_orders apps.brokers.test_shoonya --settings=config.settings.test`. Result: 18 passed. The newly added fixture module has no HTTP transport, no registry inclusion and no executable live order endpoint. Local catalog remains unchanged.
