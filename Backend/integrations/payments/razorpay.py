"""Razorpay hosted Payment Links; no payment instrument data touches WiseInvestor."""
import hashlib
import hmac
import re
import time
from urllib.parse import urlsplit

import requests
from django.conf import settings

from common.exceptions import WiseInvestorError


def valid_checkout_url(url):
    if not isinstance(url, str):
        return False
    try:
        parsed = urlsplit(url)
        return (
            parsed.scheme == "https"
            and parsed.hostname in {"rzp.io", "razorpay.com", "pay.razorpay.com"}
            and not parsed.username and not parsed.password and parsed.port in (None, 443)
        )
    except ValueError:
        return False


def create_payment_link(record):
    try:
        response = requests.post(
            "https://api.razorpay.com/v1/payment_links",
            auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET),
            json={
                "amount": int(record.amount * 100),
                "currency": record.currency,
                "accept_partial": False,
                "expire_by": int(time.time()) + 3600,
                "reference_id": record.reference.hex,
                "description": f"Subscription - {record.get_tier_display()}",
                "notify": {"sms": False, "email": False},
                "reminder_enable": False,
            },
            timeout=10,
            allow_redirects=False,
        )
        data = response.json()
        if (response.status_code not in (200, 201) or
                data.get("reference_id") != record.reference.hex or
                data.get("amount") != int(record.amount * 100) or
                data.get("currency") != record.currency or
                data.get("status") != "created" or
                not isinstance(data.get("id"), str) or
                not data["id"].startswith("plink_") or len(data["id"]) > 120 or
                not valid_checkout_url(data.get("short_url", ""))):
            raise ValueError("Unexpected payment gateway response")
        return data["id"], data["short_url"]
    except (requests.RequestException, ValueError, AttributeError, TypeError) as exc:
        raise WiseInvestorError(
            message="Payment setup could not be verified. Contact support before retrying; no plan has been unlocked.",
            code="PAYMENT_GATEWAY_UNCERTAIN", status_code=502,
        ) from None


def verify_signature(raw, signature):
    secret = settings.RAZORPAY_WEBHOOK_SECRET
    return bool(secret and signature and hmac.compare_digest(
        hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest(), signature))


def _fetch(resource, identifier, prefix):
    if not isinstance(identifier, str) or not re.fullmatch(prefix + r"[A-Za-z0-9_]{1,110}", identifier):
        raise WiseInvestorError("Invalid provider identifier.", code="PAYMENT_REFERENCE_INVALID")
    try:
        response = requests.get(f"https://api.razorpay.com/v1/{resource}/{identifier}",
            auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET), timeout=10, allow_redirects=False)
        data = response.json()
        if response.status_code != 200 or not isinstance(data, dict) or data.get("id") != identifier:
            raise ValueError
        return data
    except (requests.RequestException, ValueError, TypeError, AttributeError):
        raise WiseInvestorError("Provider payment status could not be verified.", code="PAYMENT_STATUS_UNAVAILABLE", status_code=502) from None


def fetch_payment_link(link_id):
    return _fetch("payment_links", link_id, "plink_")


def fetch_payment(payment_id):
    return _fetch("payments", payment_id, "pay_")
