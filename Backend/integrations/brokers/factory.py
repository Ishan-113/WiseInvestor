"""Broker adapter registry and factory."""
from typing import Any

from common.exceptions import BrokerIntegrationError
from common.utilities import decrypt_secret
from integrations.brokers.base import BrokerAdapter
from integrations.brokers.mock import MockBrokerAdapter


class BrokerAdapterFactory:
    """
    Registry mapping canonical `broker_code` identifiers to `BrokerAdapter`
    subclasses. New brokers (Zerodha, Angel One, Upstox, Dhan) plug in here.
    """

    _registry: dict[str, type[BrokerAdapter]] = {
        "MOCK": MockBrokerAdapter,
    }

    @classmethod
    def register(cls, broker_code: str, adapter_cls: type[BrokerAdapter]) -> None:
        cls._registry[broker_code.strip().upper()] = adapter_cls

    @classmethod
    def supported_codes(cls) -> list[str]:
        return sorted(cls._registry.keys())

    @classmethod
    def get_adapter_for_code(
        cls,
        broker_code: str,
        *,
        client_id: str = "",
        access_token: str = "",
        refresh_token: str = "",
        configuration: dict[str, Any] | None = None,
    ) -> BrokerAdapter:
        code = broker_code.strip().upper()
        adapter_cls = cls._registry.get(code)
        if adapter_cls is None:
            raise BrokerIntegrationError(
                message=f"No broker adapter registered for '{code}'.",
                code="UNSUPPORTED_BROKER",
            )
        return adapter_cls(
            client_id=client_id,
            access_token=access_token,
            refresh_token=refresh_token,
            configuration=configuration or {},
        )

    @classmethod
    def get_adapter_for_account(cls, account: Any) -> BrokerAdapter:
        """Instantiate an adapter using decrypted credentials from `UserBrokerAccount`."""
        access_token = (
            decrypt_secret(account.access_token_encrypted)
            if account.access_token_encrypted
            else ""
        )
        refresh_token = (
            decrypt_secret(account.refresh_token_encrypted)
            if account.refresh_token_encrypted
            else ""
        )
        return cls.get_adapter_for_code(
            account.broker.broker_code,
            client_id=account.broker_client_id,
            access_token=access_token,
            refresh_token=refresh_token,
            configuration=account.broker.configuration,
        )
