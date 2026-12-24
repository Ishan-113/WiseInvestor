# Local broker and UI handoff

Use this after pulling WiseInvestor main into a local development checkout. This copies code and tests, not another developer's SQLite data, broker credentials, saved sessions, route enrollment, or organization settings.

## Start and configure

1. Install the project's backend requirements in its virtual environment. From Backend run `python manage.py migrate --settings=config.settings.dev` and `python manage.py check --settings=config.settings.dev`. Back up any existing local database before applying migrations.
2. Use one command for all existing active local organizations. Preview, then apply after backing up your own SQLite database:

   - `python manage.py configure_local_broker_catalog --all-organizations --settings=config.settings.dev`
   - `python manage.py configure_local_broker_catalog --all-organizations --apply --settings=config.settings.dev`

   This repairs empty legacy Shoonya and Angel One overrides and creates missing Groww and AliceBlue ANT individual read-only local rows. New local organizations inherit the same defaults. Use `--organization YOUR_SLUG` to limit scope. The original broker-specific commands remain compatible. Compare each PC's output (mode, Connect, order capability) before rebuilding the frontend. Existing personal settings, linked accounts, custom overrides and approved hosted integrations remain intact. Zerodha, Dhan and Mock retain their existing setup; Upstox requires its approved hosted app. Angel One requires real local network header settings; connect visibility is not proof of a broker session. Shoonya's OAuth exchange requires the registered source IP, independently of its post-connection order route. Never use another member or organization's proxy credentials. A previously verified account-bound envelope is compatible only for the exact same active member and IP assignment when no independent enrollment exists.

3. Start Django at `127.0.0.1:8000` with the dev settings. In Frontend, run `flutter pub get` on a fresh checkout, then `flutter run -d web-server -t lib/user_main.dart --web-hostname 127.0.0.1 --web-port 5173 --no-pub`. If the port is busy, confirm what owns the listener before reusing or stopping it. Open `http://127.0.0.1:5173/` and sign into the same organization. Confirm **Connected Brokers** and **Investor Profile** there; a health response alone does not prove the app loaded the expected organization.
4. Check the [setup comparison](BROKER_SETUP_COMPARISON.md), [Dhan setup](DHAN_LOCAL_ORDERS.md), [Groww setup](GROWW_LOCAL_PILOT.md), and [Shoonya and Angel One setup](HOSTED_BROKER_ROLLOUT.md). Use the URLs displayed by the intended local app; localhost callbacks are usable only if the broker accepts them. Do not set an optional order postback to a login callback. Use the assigned IP display to identify the planned route; a visible IP, successful IP echo, and broker allowlist approval are different checks. Upstox remains setup-only.

## Shoonya first-connection authentication route (local development only)

After backing up the local database, apply organizations migration 0015. An active eligible membership needs an assigned IPv4 endpoint and its broker-registered address. The assignment alone does not provide proxy authentication. The authorized local operator can enroll the same member's assigned route before any broker account exists:

```powershell
cd F:\WiseInvestor\Backend
.\.venv\Scripts\python.exe manage.py configure_member_auth_proxy --membership-id MEMBER_ID --settings=config.settings.dev
```

Use that environment's membership ID (not a user or broker account ID). Enter proxy credentials interactively, never in chat, Git, the command line, or another member's settings. The command checks only the proxy's observed public IP and encrypts the credentials for the exact current member/tenant/assignment; a mismatch is rejected. It does not contact Shoonya or submit orders. Re-enroll after assignment or endpoint changes. The scoped broker setup reports missing enrollment before opening Shoonya; before sending the one-time code to GenAcsTok the backend independently rechecks the IP. This route is restricted to read-only/authentication requests and does not enable orders. Auth and read requests are broker-specific; other providers' existing documented routing requirements remain unchanged.

The hosted Shoonya browser login remains first-party and uses the browser network. If it refuses the browser before providing a code, the backend cannot change that visit's IP; obtain the exact sanitized broker error and verify the broker-approved login path. Do not paste the callback URL, OTP, secret, or authorization code into chat. A successful IP echo is not proof of broker whitelist authorization. See [Shoonya interactive OAuth](https://www.shoonya.com/api-documentation/manual-authentication-oauth), [IP whitelisting](https://www.shoonya.com/api-documentation/ip-whitelisting), and [vendor onboarding](https://www.shoonya.com/api-documentation/vendors-partners). Shared registered redirect URIs still bind protected state to the initiating membership; local personal code-paste callbacks require the original tenant setup form and broker account identity.

## AliceBlue and Upstox readiness

All local organizations share the documented AliceBlue ANT individual read-only development setup. This is not a public vendor integration or a trading permission; [AliceBlue vendor onboarding](https://ant.aliceblueonline.com/productdocumentation/Vendors/) requires its own reviewed app. Upstox hosted portfolio onboarding needs an approved Business API application and exact registered server callback. Its [current API usage policy](https://upstox.com/developer/api-documentation/api-usage-policy/#business-api-access) states new Business API onboarding is paused. The application therefore displays Configuration required and Upstox Setup consistently. With genuine approval and configured app, `manage.py broker_catalog_rollout UPSTOX --settings=config.settings.dev` previews readiness; the explicit `--apply` rollout propagates to uncustomized tenant rows, and new local tenants inherit the approved setup without enabling trading. Do not run apply without approved credentials and correct callback.

## Private personal Upstox OAuth (one account holder, local only)

The separate personal pilot uses the account holder's own Upstox Developer app key and secret, not the approved Business app configuration. Only an explicit active, verified local membership can use it; the default is OFF. To test privately on the account holder's own PC, set `UPSTOX_PERSONAL_PILOT_MEMBERSHIP_ID` in the local Backend/.env to that person's own organization membership ID (not user or account ID) and restart Django bound to `127.0.0.1`. Never commit the setting with a live membership ID or share keys, secrets, tokens or callback values. A remote request, another tenant/member, or disabled pilot must not link or access the pilot's private broker data. Do not enable the pilot for customer/public multi-user use.

For the opted-in local owner, open Broker Connections > Upstox Setup > Personal Upstox setup. Register the exact `http://127.0.0.1:5173/upstox-personal-callback.html` redirect in the personal app if Upstox accepts it. Enter the expected Upstox UCC/user ID and app key/secret, generate the sign-in link and use the broker's own site for all login credentials/OTP. Return page scrubs the query and displays the one-time code and state. Paste both into the original setup form, then Connect portfolio. Attempts expire and are bound to the exact member/tenant/app and expected identity. The app key/secret is not saved; only the encrypted session token is retained. Token expires daily at 03:30 IST; reconnect with fresh authorization. Local manual portfolio reads only, no automatic background sync, public data sharing, orders, or approval bypass. [Official OAuth documentation](https://upstox.com/developer/api-documentation/authentication/) and [API usage policy](https://upstox.com/developer/api-documentation/api-usage-policy/). No actual authorization has been tested here; use only your own authorized private account.

## Offline checks

From Backend, using the local virtual environment:

    python manage.py test apps.users.tests_profile apps.brokers.tests_dhan apps.brokers.test_groww apps.brokers.test_shoonya_personal_pilot apps.brokers.test_angelone_personal --settings=config.settings.test

From Frontend:

    node --test test/shoonya_callback.test.cjs
    flutter test --no-pub test/app_card_frosted_test.dart test/user_app/api_repositories_test.dart test/user_app/production_broker_integration_test.dart test/user_app/broker_connections_selection_test.dart

These are local and mocked checks. They do not confirm a real broker login, allowlist, postback, order acceptance, or venue fill. No live order is needed to verify this handoff.
