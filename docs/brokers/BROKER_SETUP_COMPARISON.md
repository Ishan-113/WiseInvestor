# Broker setup comparison

The common WiseInvestor flow is: assign a static IP within the organization, display it before broker connection, let the user register it with the broker, connect with the broker's supported sign-in, sync portfolio, and verify order routing for that linked account. An assignment alone does not mean the broker has allowlisted it or that trading is enabled.

| Broker | Dhansetu walkthrough | WiseInvestor now / remaining |
| --- | --- | --- |
| [Zerodha](https://youtu.be/FiPnz-fJmJg) | App key and secret, redirect/postback, IP allowlist, hosted sign-in and IP verification. | Per-user Kite setup and hosted sign-in already exist. The broker catalog now shows the assigned IP before connection. Keep signed or otherwise verified order-event webhooks separate from the login callback; do not ask the user to copy a postback URL until its receiver is implemented for that flow. |
| [Dhan](https://youtu.be/CjaGnvZU1Ik) | Client ID plus app key and secret, redirect/postback, IP allowlist, daily hosted authorization. | Local Connect now uses the personal app key/secret and Dhan-hosted consent; the old token API remains for compatibility. Callback acceptance and live sign-in are unverified. Existing order routing checks are unchanged. |
| [Angel One](https://youtu.be/Wudn_L0OiMo) | App key, client ID, broker PIN and reusable TOTP secret, session generation and IP verification. | The existing Publisher adapter depends on the broker app supporting HTTPS redirect. Do not copy persistent PIN or TOTP seed collection. Confirm the permitted app/session flow before enabling real customer linking. |
| [Upstox](https://youtu.be/n00WYqPVhBU) | App key and secret, redirect/postback, static IP and daily hosted login. | Keep the existing mocked hosted flow. Customer linking remains disabled while [new Upstox Business API onboarding is paused](https://upstox.com/developer/api-documentation/api-usage-policy/#business-api-access), unless authorized access already exists. |
| Shoonya | Not part of these four videos. | Local personal app flow and separately verified order routing exist. No customer rollout or successful live order is implied. |

The Connected Brokers page only reads the signed-in user's active IP assignment for the selected organization. It never allocates an IP during login, displays proxy credentials, auto-approves an account, or sends orders.

### Upstox setup guide

1. Open **Account > Brokers > Upstox Setup**. For an already approved Business API app, the operator configures the API key and secret in the server environment and sets the exact HTTPS callback in `UPSTOX_REDIRECT_URL`. Open [Upstox My Apps](https://account.upstox.com/developer/apps) and register the redirect shown in the dialog. The API key and secret are never collected from end users.
2. Leave the optional order postback blank unless you have a separately approved order-update integration. The sign-in callback is **not** a postback target.
3. If static IP is required, copy the assigned IP into **Static IPs** in Upstox My Apps. Changing it can invalidate existing access tokens; sign in again afterward.
4. Continue to Upstox sign-in using the approved app. Enter PIN/OTP only on Upstox. Reconnect after the session expires.
5. On the connected account, select **Check registered IP**. WiseInvestor makes a read-only request and compares the assigned IP with the registered primary/secondary addresses. Unavailable or masked data is not treated as a match. This check does not validate the live egress route or grant trading access.

An inactive or unconfigured catalog entry shows a non-submitting preview. No personal-app workaround, postback listener, or new order permissions are enabled.
