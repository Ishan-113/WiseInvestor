"""Abstract payment gateway interface and mock gateway adapter."""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal
import hashlib
import hmac
import json
from typing import Any
import uuid

from django.conf import settings

from common.exceptions import ValidationError


@dataclass(frozen=True)
class GatewayOrderResult:
    gateway: str
    gateway_order_id: str
    amount: Decimal
    currency: str
    checkout_payload: dict[str, Any]


class PaymentGatewayAdapter(ABC):
    gateway_code: str = "BASE"

    @abstractmethod
    def create_checkout_order(
        self,
        *,
        amount: Decimal,
        currency: str,
        receipt: str,
        notes: dict[str, Any] | None = None,
    ) -> GatewayOrderResult:
        """Create a checkout order at the payment gateway."""

    @abstractmethod
    def verify_webhook_signature(
        self, raw_body: bytes, signature: str
    ) -> bool:
        """Verify incoming payment gateway webhook signature."""


class MockPaymentGatewayAdapter(PaymentGatewayAdapter):
    """Sandbox payment gateway for local development and testing."""

    gateway_code = "MOCK_PAY"

    @staticmethod
    def _webhook_secret() -> bytes:
        secret = getattr(settings, "PAYMENT_WEBHOOK_SECRET", settings.SECRET_KEY)
        return secret.encode("utf-8")

    def create_checkout_order(
        self,
        *,
        amount: Decimal,
        currency: str,
        receipt: str,
        notes: dict[str, Any] | None = None,
    ) -> GatewayOrderResult:
        gateway_order_id = f"order_mock_{uuid.uuid4().hex[:14]}"
        return GatewayOrderResult(
            gateway=self.gateway_code,
            gateway_order_id=gateway_order_id,
            amount=amount,
            currency=currency,
            checkout_payload={
                "gateway": self.gateway_code,
                "gateway_order_id": gateway_order_id,
                "amount_paise": int(amount * 100),
                "currency": currency,
                "receipt": receipt,
                "notes": notes or {},
            },
        )

    def verify_webhook_signature(self, raw_body: bytes, signature: str) -> bool:
        if not signature:
            return False
        expected = hmac.new(
            self._webhook_secret(), raw_body, hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(expected, signature.strip())

    @classmethod
    def sign_payload(cls, payload: dict[str, Any]) -> str:
        """Helper to generate valid mock HMAC signatures in dev/tests."""
        raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        return hmac.new(cls._webhook_secret(), raw, hashlib.sha256).hexdigest()


class PaymentGatewayFactory:
    _registry: dict[str, type[PaymentGatewayAdapter]] = {
        "MOCK_PAY": MockPaymentGatewayAdapter,
    }

    @classmethod
    def get_adapter(cls, gateway_code: str = "MOCK_PAY") -> PaymentGatewayAdapter:
        code = gateway_code.strip().upper()
        if code == "MOCK_PAY" and not (
            (getattr(settings, "SETTINGS_MODULE", "") == "config.settings.test"
             or (settings.DEBUG and getattr(settings, "SETTINGS_MODULE", "") == "config.settings.dev"))
            and getattr(settings, "PAYMENT_CHECKOUT_MODE", "DISABLED") == "DEMO"
        ):
            raise ValidationError(message="Mock payments are disabled outside local demo mode.", code="MOCK_PAYMENT_DISABLED")
        adapter_cls = cls._registry.get(code)
        if adapter_cls is None:
            raise ValidationError(
                message=f"Unsupported payment gateway '{code}'.",
                code="UNSUPPORTED_PAYMENT_GATEWAY",
            )
        return adapter_cls()
