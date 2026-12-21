# Local Groww personal pilot

After pulling, from Backend run the following for your local organization:

    python manage.py configure_groww_personal_catalog --organization <slug> --settings=config.settings.dev

Review the preview, then add --apply to enable the local Connect form. Existing enabled pilot rows also work without rerunning the command. Start the Django dev backend and Flutter web on localhost. No database or broker secrets should go into Git.

1. In **Connected Brokers → Groww → Connect**, select **Open Groww API page**. Create an API Key at Groww and complete today's approval on Groww's side.
2. Enter your Groww Client ID (UCC), API Key and API Secret, then **Save Groww details & connect**. WiseInvestor exchanges the approved key, checks the returned account, and only then stores the app details and session encrypted. When the session expires, approve again on Groww and reconnect using saved details. Disconnect removes stored Groww credentials. The optional manual-token form remains available.
3. **Execution IP** shows the organization-assigned IP for your account. **Check API server IP** makes a read-only public IP probe with no credentials or orders. A match is not proof of Groww allowlisting or an approved trading route. A mismatch leaves trading unavailable. No callback or postback is needed for daily approval. If the API setup form asks for a Redirect URL, the local Connect dialog provides a copyable optional return page at http://127.0.0.1:5173/groww-callback.html. That page does not exchange credentials or verify broker acceptance.

Use Sync Portfolio after connecting. Funds, holdings and positions use Groww's private account APIs. Holdings are matched by exact ISIN and symbol against the local equity master; valuations require the linked account's quote access. If a listing or value cannot be verified, the sync fails rather than writing guessed prices or clearing the old snapshot. This is not a shared market data feed.

A real order flow is a separate step: confirm Groww permits the target use case, verify a real pilot account, reconcile provider instrument mappings, and use the account's verified Groww-whitelisted static route. No live orders were sent during development.