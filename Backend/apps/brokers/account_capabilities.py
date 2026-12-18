"""Account-level capabilities for a verified private local Zerodha test."""
from integrations.brokers.exceptions import BrokerConfigurationError
from integrations.brokers.factory import BrokerAdapterFactory
from integrations.brokers.zerodha_order_egress import local_order_session, route_is_enforced


def account_capabilities(account):
    broker = account.broker
    base = dict(broker.effective_capabilities)
    if broker.broker_code != "ZERODHA" or not route_is_enforced():
        return base

    # On a local instance enforcing assigned egress, a shared catalog flag
    # must not make any other account eligible.
    base["orders"] = False
    try:
        with local_order_session(account):
            caps = BrokerAdapterFactory.get_adapter_class("ZERODHA").get_capabilities(
                broker.configuration
            )
            base["orders"] = bool(caps.orders)
    except BrokerConfigurationError:
        pass
    return base
