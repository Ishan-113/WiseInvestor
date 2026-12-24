"""Broker adapter registry and factory."""
from typing import Any

from common.exceptions import BrokerIntegrationError
from common.utilities import decrypt_secret
from integrations.brokers.base import BrokerAdapter
from integrations.brokers.aliceblue import AliceBlueBrokerAdapter
from integrations.brokers.dhan import DhanBrokerAdapter
from integrations.brokers.groww import GrowwBrokerAdapter
from integrations.brokers.hosted_login import HOSTED_ADAPTERS
from integrations.brokers.hosted_orders import HostedOrders
from integrations.brokers.mock import MockBrokerAdapter
from integrations.brokers.zerodha import ZerodhaBrokerAdapter
from integrations.brokers.upstox_personal import LocalPersonalUpstoxAdapter, is_personal_upstox


class BrokerAdapterFactory:
    """
    Registry mapping canonical `broker_code` identifiers to `BrokerAdapter`
    subclasses. New brokers (Zerodha, Angel One, Upstox, Dhan) plug in here
    without changing business services or API views.
    """

    _registry: dict[str, type[BrokerAdapter]] = {
        "MOCK": MockBrokerAdapter,
        "ZERODHA": ZerodhaBrokerAdapter,
        "DHAN": DhanBrokerAdapter,
        "GROWW": GrowwBrokerAdapter,
        "ALICEBLUE": AliceBlueBrokerAdapter,
        **HOSTED_ADAPTERS,
    }

    @classmethod
    def register(
        cls, broker_code: str, adapter_cls: type[BrokerAdapter]
    ) -> None:
        code = broker_code.strip().upper()
        if not code:
            raise ValueError("Broker adapter code cannot be empty.")
        if not isinstance(adapter_cls, type) or not issubclass(
            adapter_cls, BrokerAdapter
        ):
            raise TypeError(
                f"Adapter for '{code}' must subclass BrokerAdapter."
            )
        cls._registry[code] = adapter_cls

    @classmethod
    def unregister(cls, broker_code: str) -> None:
        cls._registry.pop(broker_code.strip().upper(), None)

    @classmethod
    def is_registered(cls, broker_code: str) -> bool:
        return broker_code.strip().upper() in cls._registry

    @classmethod
    def supported_codes(cls) -> list[str]:
        return sorted(cls._registry.keys())

    @classmethod
    def get_adapter_class(cls, broker_code: str) -> type[BrokerAdapter]:
        code = broker_code.strip().upper()
        adapter_cls = cls._registry.get(code)
        if adapter_cls is None:
            raise BrokerIntegrationError(
                message=f"No broker adapter registered for '{code}'.",
                code="UNSUPPORTED_BROKER",
            )
        return adapter_cls

    @classmethod
    def get_adapter_for_code(
        cls,
        broker_code: str,
        *,
        client_id: str = "",
        access_token: str = "",
        refresh_token: str = "",
        api_key: str = "",
        api_secret: str = "",
        configuration: dict[str, Any] | None = None,
    ) -> BrokerAdapter:
        adapter_cls = cls.get_adapter_class(broker_code)
        return adapter_cls(
            client_id=client_id,
            access_token=access_token,
            refresh_token=refresh_token,
            api_key=api_key,
            api_secret=api_secret,
            configuration=configuration or {},
        )

    @classmethod
    def get_adapter_for_broker(cls, broker: Any) -> BrokerAdapter:
        """Instantiate a pre-authentication adapter for a catalog `Broker`."""
        return cls.get_adapter_for_code(
            broker.broker_code,
            configuration=broker.configuration,
        )

    @classmethod
    def get_adapter_for_account(cls, account: Any) -> BrokerAdapter:
        """Instantiate an adapter using decrypted credentials from `UserBrokerAccount`."""
        access_token = (
            decrypt_secret(account.access_token_encrypted)
            if account.access_token_encrypted
            else ""
        )
        if is_personal_upstox(account):
            return LocalPersonalUpstoxAdapter(owner_id=account.user_id, organization_id=account.organization_id,
                client_id=account.broker_client_id, access_token=access_token)
        refresh_token = (
            decrypt_secret(account.refresh_token_encrypted)
            if account.refresh_token_encrypted
            else ""
        )
        api_key = (
            decrypt_secret(account.api_key_encrypted)
            if getattr(account, "api_key_encrypted", "")
            else ""
        )
        api_secret = (
            decrypt_secret(account.api_secret_encrypted)
            if getattr(account, "api_secret_encrypted", "")
            else ""
        )
        adapter = cls.get_adapter_for_code(
            account.broker.broker_code,
            client_id=account.broker_client_id,
            access_token=access_token,
            refresh_token=refresh_token,
            api_key=api_key,
            api_secret=api_secret,
            configuration=account.broker.configuration,
        )
        if isinstance(adapter, (ZerodhaBrokerAdapter, DhanBrokerAdapter, HostedOrders)):
            adapter.bind_order_account(account)
        return adapter
