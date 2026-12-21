# Local broker and UI handoff

Use this after pulling WiseInvestor main into a local development checkout. This copies code and tests, not another developer's SQLite data, broker credentials, saved sessions, route enrollment, or organization settings.

## Start and configure

1. Install the project's backend requirements in its virtual environment. From Backend run `python manage.py migrate --settings=config.settings.dev` and `python manage.py check --settings=config.settings.dev`. Back up any existing local database before applying migrations.
2. Use an existing, active local organization. For missing personal pilot cards only, preview each command below. Add `--apply` to the individual command when you want that pilot on your local organization. A dry run confirms the local settings and organization exist; it does not guarantee there is no conflict with an existing integration. If apply reports a conflict, stop and leave that integration intact.

   - `python manage.py configure_shoonya_personal_catalog --organization YOUR_SLUG --settings=config.settings.dev`
   - `python manage.py configure_angelone_personal_catalog --organization YOUR_SLUG --settings=config.settings.dev`
   - `python manage.py configure_groww_personal_catalog --organization YOUR_SLUG --settings=config.settings.dev`

3. Start Django at `127.0.0.1:8000` with the dev settings. In Frontend, run `flutter pub get` on a fresh checkout, then `flutter run -d web-server -t lib/user_main.dart --web-hostname 127.0.0.1 --web-port 5173 --no-pub`. If the port is busy, confirm what owns the listener before reusing or stopping it. Open `http://127.0.0.1:5173/` and sign into the same organization. Confirm **Connected Brokers** and **Investor Profile** there; a health response alone does not prove the app loaded the expected organization.
4. Check the [setup comparison](BROKER_SETUP_COMPARISON.md), [Dhan setup](DHAN_LOCAL_ORDERS.md), [Groww setup](GROWW_LOCAL_PILOT.md), and [Shoonya and Angel One setup](HOSTED_BROKER_ROLLOUT.md). Use the URLs displayed by the intended local app; localhost callbacks are usable only if the broker accepts them. Do not set an optional order postback to a login callback. Use the assigned IP display to identify the planned route; a visible IP, successful IP echo, and broker allowlist approval are different checks. Upstox remains setup-only.

## Offline checks

From Backend, using the local virtual environment:

    python manage.py test apps.users.tests_profile apps.brokers.tests_dhan apps.brokers.test_groww apps.brokers.test_shoonya_personal_pilot apps.brokers.test_angelone_personal --settings=config.settings.test

From Frontend:

    node --test test/shoonya_callback.test.cjs
    flutter test --no-pub test/app_card_frosted_test.dart test/user_app/api_repositories_test.dart test/user_app/production_broker_integration_test.dart test/user_app/broker_connections_selection_test.dart

These are local and mocked checks. They do not confirm a real broker login, allowlist, postback, order acceptance, or venue fill. No live order is needed to verify this handoff.
