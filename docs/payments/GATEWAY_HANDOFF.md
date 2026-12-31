# Subscription checkout handover

Intuvane supports organization-scoped manual UPI QR for one-time paid-tier selection and upgrades. The optional Razorpay hosted Payment Links integration remains available only when explicitly configured.
The account owner completes merchant onboarding, financial-services eligibility, and bank settlement in Razorpay.
No bank, card, UPI PIN, or merchant key is collected in Flutter.

## Configuration (server environment only)

Copy placeholders from Backend/.env.example into private Backend/.env or the production secret store:

- PAYMENT_CHECKOUT_MODE: DISABLED (safe production default), DEMO (loopback development), RAZORPAY_TEST (debug development/test using test credentials), RAZORPAY_LIVE (DEBUG=False and live credentials).
- RAZORPAY_KEY_ID: merchant API key ID.
- RAZORPAY_KEY_SECRET: private merchant API key secret.
- RAZORPAY_WEBHOOK_SECRET: independent webhook signing secret.
- RAZORPAY_ACCOUNT_ID: merchant account ID from Razorpay.

Never commit credentials, database, payment links or real payment payloads. Use separate development/test data and production credentials/data. Demo and test records do not demonstrate real money collection. Do not copy test membership tiers into production.

## Provider configuration

1. Owner signs in to Razorpay, completes merchant verification including bank/settlement and secures approval for the business.
2. Configure standard Payment Links and automatic capture.
3. On a reachable HTTPS deployment, register POST /api/v1/payments/razorpay/webhook/ and subscribe to payment_link.paid, payment_link.cancelled, payment_link.expired. Localhost alone cannot receive those callbacks.
4. Verify the merchant/account/event and webhook signature in test mode before enabling live mode. Keep the webhook secret consistent until outstanding webhook deliveries are reconciled.
5. Use Super Admin > Payment Gateway for missing-setting indicators and the endpoint. The panel deliberately never prints keys. Configured is not proof of merchant approval or a successful gateway call.

## Flow

Free is zero cost; Silver INR 500, Gold INR 1000, Platinum INR 1500. Prices are server-owned.
Paid checkout creates one tenant-member-scoped pending record, an expiring provider link, and no entitlement. The customer opens hosted payment, personally completes it, then returns to the app and chooses Check payment status. The signed provider webhook must match the merchant account, link ID, reference, full amount/currency, and captured payment ID before activation. Replays do not charge or activate again. A captured payment upgrades the existing membership and invokes existing IP reservation and strategy onboarding only once. Lower tiers never overwrite a higher one. Unverified callbacks and browser success claims are not trusted.

If the link creation response is uncertain, the register displays reconciliation required. Do not create replacement links until the merchant checks the reference in the provider dashboard and resolves the original. Cancel/expire events permit a new checkout. The investor status check can also reconcile a known pending link with authenticated provider GET requests. No new payment is created. For an uncertain creation, find the exact link ID by reference in the merchant dashboard, then run python manage.py reconcile_subscription_checkout --reference UUID --link-id plink_ID with the deployed settings. The command validates the link and any capture before updating local status, never sends a payment, and will not attach an unrelated link. No automatic refunds, recurring mandates, prorating, payouts or settlement transfers are implemented. Refunds/chargebacks must be handled by the merchant and reconciled with membership access before production rollout. Current tiers retain the existing one-time selection model; expiry/renewal policy needs a separate product decision.

## Records and testing

Investor > Subscription > Payment history; Organization > Subscriptions > Payment Register; Super Admin > Payment Gateway and Django Admin > Subscription Payment Register. Provider webhook audit stores only link reference and event metadata, not raw payment instrument/customer details.
Migration payments 0003 adds fields with demo defaults; back up database and run migrate before restarting.
Run python manage.py test apps.payments apps.subscriptions apps.organizations.tests_ip_allocation --settings=config.settings.test and Flutter checkout tests. Mock provider calls do not submit payments. Gateway E2E, settlement, refund and reconciliation acceptance must be done by the merchant before live mode.

Official references: https://razorpay.com/docs/payments/payment-links/apis ; https://razorpay.com/docs/webhooks ; https://razorpay.com/docs/api/payments/payment-links .


## Investor experience

The tenant-branded checkout activates the paid subscription first. A first-time paid subscriber must then verify a same-tenant non-demo broker and complete the server-backed strategy questionnaire before opening the dashboard. Returning users resume the pending step without paying again; completed and legacy memberships retain access. Free users retain optional broker setup and no strategy questionnaire. Broker linking and strategy preferences are not payment prerequisites. The in-app brand and tenant receipt do not determine the payment provider merchant identity or settlement bank. This implementation uses a central configured merchant; separate tenant payouts would require a distinct approved merchant/linked-account design. Real verification requires isolated test credentials and a public HTTPS webhook endpoint; localhost cannot receive gateway webhooks directly.

Local DEMO path: Make payment -> payment summary -> Demo payment -> simulated gateway -> choose UPI/Card/Net banking -> Complete demo payment. The method is a UI simulation only, not payment data or a real provider transaction. The existing backend receipt is written only on final confirmation.

After selecting a simulated method, Continue to payment details opens its sample-only form. Use sample details fills non-sensitive placeholders. Complete demo payment is enabled only then; no real details can be typed, transmitted, or logged.

## Manual QR checkout

31 December 2026 – shared platform implementation; real enablement pending

Keep the existing checkout mode and leave `MANUAL_QR_OWNERS` empty. Before any rollout the owner must approve the receiving account, QR destination and exact beneficiary, authorized reconciler for each tenant, prices, 15-minute display window, credit matching procedure, proof retention and access, support contact, rejected or disputed payments, refunds and subscription terms. Verify private database and backup protection, shared rate-limit cache, request size limits, HTTPS and concurrent approvals on the intended database. Resolve outstanding gateway checkouts before switching modes.

**Configuration after approval**. Payments migrations 0004 and 0005 add the private records and late review state. The server recognizes PAYMENT_CHECKOUT_MODE=MANUAL_QR with MANUAL_QR_OWNERS set to comma-separated organization-ID=user-ID pairs. Only an active, verified, designated tenant administrator may configure the beneficiary through authenticated multipart POST to /api/v1/payments/manual-qr/configure/ with organization_slug, payee, qr and verified=true. Independently check the QR destination before attesting. Upload validation checks the image format, not the destination. Rotation preserves earlier instructions for reconciliation.

**Platform-wide setup UI (31 December)**. A platform operator may set the server-wide `PAYMENT_CHECKOUT_MODE=MANUAL_QR` and approved `MANUAL_QR_OWNERS=<org-id>=<admin-user-id>,...` in the private environment only after owner approval. This is not a Superadmin UI toggle; without this setting the safe default is DISABLED. Super Admin > Payment Gateway reports configured/effective mode and per-active-organization readiness, not QR images, payees or credentials. Each designated, active, verified organization billing admin signs into their own tenant admin portal, opens Subscriptions > Review QR payments > Configure approved payment QR, supplies their approved payee and PNG/JPEG QR, independently verifies the receiving account and checks the attestation, then saves. This calls the same existing validated configuration service as the API. Unconfigured tenants cannot create paid checkout. Never put real QR images in source. No production activation, environment change or bank verification was performed for the isolated synthetic walkthrough. Browser proof-picker demo was blocked by browser tooling; the actual authenticated application API submitted synthetic evidence, and the rendered admin approval and investor Gold activation were verified.

**Customer**. Choose a paid plan, confirm the exact INR amount and payee, then submit a 12-digit UTR and a private PNG or JPEG receipt (2 MiB maximum before and after conversion, 4 million pixels). Track the reference in payment history. Expiry hides the QR but cannot stop a bank transfer. If already paid, never pay again. Submit proof against the original reference even after expiry. Close as unpaid only if no transfer was made.

**Reconciler**. Open the organization subscription register and select Review QR payments. Compare the original request and private proof with the credited entry in the approved receiving ledger. Enter amount, UTR, payee, unique ledger reference and decision reason, then attest and approve. Reject with a reason only after resolving discrepancies. Leave uncertain or delayed credits pending for support. Review decisions in Decision history. The app does not read bank statements or send refunds.

Approval upgrades only the original membership through existing one-time signup tiers. It cannot lower a higher tier or extend a dated subscription. Same-tier renewals, prorating, exception handling after a final rejection and refund policy need owner decisions. Disabling QR stops new submissions and reviews. Preserve pending records and arrange support coverage before any switch.
