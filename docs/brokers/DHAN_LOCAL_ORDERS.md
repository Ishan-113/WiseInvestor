# Local Dhan order pilot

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
