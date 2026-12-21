# Local Dhan order pilot

## Connect with Dhan sign-in (local pilot)

1. Start Django with `config.settings.dev` and open the local Flutter web app. In **Connected Brokers → DhanHQ API → Connect**, copy the displayed Redirect URL. On the standard local server it is `http://127.0.0.1:5173/dhan-callback.html`.
2. On Dhan Web, open **My Profile → Get Trading & Data APIs → API Key**, register that exact URL, and generate your personal app key and secret. Postback is optional for sign-in; WiseInvestor does not provide a Dhan postback receiver here. If Dhan rejects HTTP loopback, stop rather than using an unrelated callback.
3. In WiseInvestor enter your **Dhan Client ID, API Key and API Secret**, prepare the sign-in, then choose **Open Dhan sign-in**. Enter passwords and OTPs only on Dhan.
4. Copy only the returned **Token ID** into the original setup form and select **Verify & Connect**. The backend checks the returned Client ID and saves the encrypted access token, not the app key/secret. Use **Sync Portfolio** after connection. A new Dhan sign-in is required when the session expires.

A callback loading locally does not verify that Dhan accepted its registration, that live portfolio data is accessible, or that Dhan accepted the assigned order IP. This flow does not activate trading or change the existing order checks. No local database or credentials are included when you pull the code. The existing direct-token API remains for compatibility, but the normal Connect dialog does not ask customers for an access token.


Regular single-leg NSE/BSE cash-equity orders only. GTT, AMO and multi-leg orders are not enabled. An acknowledgment is not a fill.

1. In Dhan Web, register the IP shown in your organization’s **Users IP** tab: **My Profile → Get Trading & Data APIs → Add Static IP**. Generate a fresh token after registering the IP.
2. Connect Dhan in WiseInvestor. Find the account’s WiseInvestor record ID under **Django Admin → User broker accounts** (not the Dhan Client ID).
3. In PowerShell, enroll the assigned proxy. This checks the outgoing IP and sends no order. Enter proxy credentials only at the prompts.

```powershell
cd F:\WiseInvestor\Backend
.\.venv\Scripts\python.exe manage.py configure_dhan_proxy --account-id <WISEINVESTOR_ACCOUNT_ID> --settings=config.settings.dev
```

4. If necessary, verify the registered IP and Orders Allowed flag with Dhan Web’s read-only **Get Static IP** check.
5. Review and submit personally in WiseInvestor. If Dhan does not acknowledge a submission, check the Dhan order book before taking further action.

Refresh the local mapping import every seven days. Omit `--apply` for a dry run.

```powershell
.\.venv\Scripts\python.exe manage.py import_dhan_equity_mappings --apply --settings=config.settings.dev
```

Dhan references: [Static IP setup](https://dhan.co/support/platforms/dhanhq-api/why-i-am-unable-to-modify-my-ip-address/) and [public instrument master](https://github.com/dhan-oss/dhanhq-skills/blob/main/skills/dhanhq/references/instruments.md).
