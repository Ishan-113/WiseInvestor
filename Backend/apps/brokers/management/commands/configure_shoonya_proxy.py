"""Verify and enroll a connected personal Shoonya account's local proxy."""
from .configure_zerodha_proxy import Command as ConfigureProxyCommand


class Command(ConfigureProxyCommand):
    help = "Verify the assigned local Shoonya proxy. Never submits a trade."
    broker_code = "SHOONYA"
    broker_name = "Shoonya"