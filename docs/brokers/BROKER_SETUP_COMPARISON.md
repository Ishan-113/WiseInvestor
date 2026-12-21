# Broker setup comparison

The common WiseInvestor flow is: assign a static IP within the organization, display it before broker connection, let the user register it with the broker, connect with the broker's supported sign-in, sync portfolio, and verify order routing for that linked account. An assignment alone does not mean the broker has allowlisted it or that trading is enabled.

| Broker | Dhansetu walkthrough | WiseInvestor now / remaining |
| --- | --- | --- |
| [Zerodha](https://youtu.be/FiPnz-fJmJg) | App key and secret, redirect/postback, IP allowlist, hosted sign-in and IP verification. | Per-user Kite setup and hosted sign-in already exist. The broker catalog now shows the assigned IP before connection. Keep signed or otherwise verified order-event webhooks separate from the login callback; do not ask the user to copy a postback URL until its receiver is implemented for that flow. |
| [Dhan](https://youtu.be/CjaGnvZU1Ik) | Client ID plus app key and secret, redirect/postback, IP allowlist, daily hosted authorization. | Current supported flow uses client ID and a broker-issued access token, with account-specific order routing. Dhan's hosted app consent flow would be a separate enhancement; it is not implied by the existing token form. |
| [Angel One](https://youtu.be/Wudn_L0OiMo) | App key, client ID, broker PIN and reusable TOTP secret, session generation and IP verification. | The existing Publisher adapter depends on the broker app supporting HTTPS redirect. Do not copy persistent PIN or TOTP seed collection. Confirm the permitted app/session flow before enabling real customer linking. |
| [Upstox](https://youtu.be/n00WYqPVhBU) | App key and secret, redirect/postback, static IP and daily hosted login. | Keep the existing mocked hosted flow. Customer linking remains disabled while [new Upstox Business API onboarding is paused](https://upstox.com/developer/api-documentation/api-usage-policy/#business-api-access), unless authorized access already exists. |
| Shoonya | Not part of these four videos. | Local personal app flow and separately verified order routing exist. No customer rollout or successful live order is implied. |

The Connected Brokers page only reads the signed-in user's active IP assignment for the selected organization. It never allocates an IP during login, displays proxy credentials, auto-approves an account, or sends orders.

### Upstox setup guide

Connected Brokers has an Upstox Setup entry even while the broker is unavailable. It shows the approved app and callback prerequisites, the tenant-scoped assigned IP, hosted sign-in, and the distinction between linking and verified order routing. For an inactive catalog entry it is a non-submitting preview: no personal keys, no authorize request and no order can originate from it. Once an approved app is configured and the catalog is enabled, Continue opens the existing hosted sign-in; this is not a new per-user credential flow.
