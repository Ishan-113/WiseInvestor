"""Intersect broker policies with account-level order eligibility."""
from integrations.brokers.exceptions import BrokerConfigurationError
from integrations.brokers.factory import BrokerAdapterFactory
from integrations.brokers.hosted_login import HOSTED_ADAPTERS
from integrations.brokers.zerodha_order_egress import dhan_order_session, local_order_session, route_is_enforced


def account_capabilities(account):
    broker = account.broker
    from integrations.brokers.upstox_personal import is_personal_upstox, pilot_membership
    from common.middleware import local_pilot_request
    if is_personal_upstox(account):
        enabled = local_pilot_request() and bool(pilot_membership(account.user_id, account.organization_id))
        return {"orders":False,"quotes":False,"websocket":False,"funds":enabled,"holdings":enabled,"positions":enabled}
    base = dict(broker.effective_capabilities)
    if adapter_cls := HOSTED_ADAPTERS.get(broker.broker_code):
        base["orders"] = adapter_cls.orders_enabled_for(account)
        return base
    if broker.broker_code == "DHAN":
        base["orders"] = False
        try:
            with dhan_order_session(account):
                base["orders"] = True
        except BrokerConfigurationError:
            pass
        return base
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
