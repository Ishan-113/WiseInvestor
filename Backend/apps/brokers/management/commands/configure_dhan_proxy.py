"""Verify and enroll a connected Dhan account's local assigned route."""
from .configure_zerodha_proxy import Command as ConfigureProxyCommand


class Command(ConfigureProxyCommand):
    help = "Verify and save credentials for an assigned local Dhan proxy. Never submits a trade."
    broker_code = "DHAN"
    broker_name = "Dhan"
