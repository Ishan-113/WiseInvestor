"""Enroll a local account's existing assigned proxy without exposing credentials."""
import sys
from getpass import getpass
from ipaddress import ip_address
from pathlib import Path

import requests
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone

from apps.brokers.models import UserBrokerAccount
from apps.organizations.models import LocalZerodhaEgressCredential
from integrations.brokers.exceptions import BrokerConfigurationError
from integrations.brokers.zerodha_order_egress import (
    assigned_egress_route, assigned_proxy_url, credential_binding, protect_proxy_credentials,
)


def observed_ip(proxy_url):
    # The check sends no broker token, order, or recommendation information.
    with requests.Session() as session:
        session.trust_env = False
        session.proxies = {"https": proxy_url}
        response = session.get("https://api.ipify.org", timeout=12, allow_redirects=False)
        if response.status_code != 200:
            raise ValueError("IP check did not return HTTP 200")
        return ip_address(response.text.strip())


class Command(BaseCommand):
    help = "Verify and save credentials for an already assigned local Zerodha proxy. Never submits a trade."

    broker_code = "ZERODHA"
    broker_name = "Zerodha"

    def add_arguments(self, parser):
        parser.add_argument("--account-id", type=int, required=True)

    def handle(self, *args, **options):
        if not (settings.DEBUG and getattr(settings, "ZERODHA_LOCAL_DATABASE_EGRESS", False)):
            raise CommandError("This command is available only in the local development configuration.")
        database = connection.settings_dict
        local = (
            connection.vendor == "sqlite"
            and Path(database["NAME"]).resolve().is_relative_to(settings.BASE_DIR)
        ) or (
            connection.vendor == "postgresql"
            and database["HOST"] in {"127.0.0.1", "::1", "localhost"}
        )
        if not local or not sys.stdin.isatty():
            raise CommandError("Run this in an interactive terminal against your local development database.")
        account = UserBrokerAccount.objects.filter(
            pk=options["account_id"], broker__broker_code=self.broker_code,
            status=UserBrokerAccount.Status.CONNECTED,
        ).first()
        assignment = assigned_egress_route(account)
        if assignment is None:
            raise CommandError(f"No active IP is assigned to this connected {self.broker_name} account.")
        endpoint = assignment.endpoint
        binding = credential_binding(account, assignment)
        self.stdout.write(f"Testing assigned IP {endpoint.public_ip} through {endpoint.proxy_host}.")
        self.stdout.write(f"This contacts an IP-check service, not {self.broker_name}. No order is sent.")
        username = getpass("Proxy username: ").strip()
        password = getpass("Proxy password: ")
        try:
            actual_ip = observed_ip(assigned_proxy_url(endpoint, username, password))
            if actual_ip != ip_address(endpoint.public_ip):
                raise CommandError("The proxy's public IP did not match the assignment. Nothing was saved.")
            secret = protect_proxy_credentials({
                "route": binding, "username": username, "password": password,
            })
        except (BrokerConfigurationError, requests.RequestException, ValueError):
            raise CommandError("Proxy verification failed. Check the proxy credentials and HTTPS settings.") from None
        with transaction.atomic():
            current = assigned_egress_route(account)
            if current is None or credential_binding(account, current) != binding:
                raise CommandError("The assignment changed during verification. Nothing was saved.")
            LocalZerodhaEgressCredential.objects.update_or_create(
                account=account, defaults=dict(
                    assignment=current, credential_encrypted=secret, verified_at=timezone.now(),
                ),
            )
        self.stdout.write(self.style.SUCCESS("Assigned IP matched. Local route enrolled. No trade was submitted."))
