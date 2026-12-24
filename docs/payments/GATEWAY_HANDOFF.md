# Subscription checkout handover

WiseInvestor uses Razorpay hosted Payment Links for one-time paid-tier selection and upgrades.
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
