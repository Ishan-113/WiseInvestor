"""Local operator enrollment before connecting a supported broker account."""
import sys
from getpass import getpass
from ipaddress import ip_address
from pathlib import Path

import requests
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from apps.organizations.models import OrganizationMembership, LocalMemberAuthEgressCredential
from integrations.brokers.exceptions import BrokerConfigurationError
from integrations.brokers.zerodha_order_egress import (
    assigned_egress_route_for_member, assigned_proxy_url, member_credential_binding,
    protect_proxy_credentials,
)
from .configure_zerodha_proxy import observed_ip


class Command(BaseCommand):
    help = "Verify and enroll an existing assigned member IP for local Shoonya authorization/read-only requests. No broker contact or trades."

    def add_arguments(self, parser):
        parser.add_argument("--membership-id", type=int, required=True)

    @sensitive_variables()
    def handle(self, *args, **options):
        if not (settings.DEBUG and settings.SETTINGS_MODULE == "config.settings.dev"
                and getattr(settings, "ZERODHA_LOCAL_DATABASE_EGRESS", False)):
            raise CommandError("This command is only available in local development.")
        database = connection.settings_dict
        local = (
            connection.vendor == "sqlite"
            and Path(database["NAME"]).resolve().is_relative_to(settings.BASE_DIR)
        ) or (
            connection.vendor == "postgresql"
            and database["HOST"] in {"127.0.0.1", "::1", "localhost"}
        )
        if not local or not sys.stdin.isatty():
            raise CommandError("Run in an interactive terminal against your local development database.")
        membership = OrganizationMembership.objects.filter(pk=options["membership_id"], is_active=True).first()
        assignment = assigned_egress_route_for_member(membership.user_id, membership.organization_id) if membership else None
        if (assignment is None or assignment.membership_id != membership.pk
                or membership.signup_plan == "FREE"
                or ip_address(assignment.endpoint.public_ip).version != 4):
            raise CommandError("No active IPv4 assignment was found for this membership.")
        endpoint = assignment.endpoint
        binding = member_credential_binding(assignment)
        self.stdout.write(f"Testing assigned IP {endpoint.public_ip} via {endpoint.proxy_host} for membership {membership.pk}, organization {membership.organization_id}.")
        self.stdout.write("Only an IP-check service will be contacted. Your broker is not contacted; no trade is sent.")
        username = getpass("Proxy username: ").strip()
        password = getpass("Proxy password: ")
        try:
            actual_ip = observed_ip(assigned_proxy_url(endpoint, username, password))
            if actual_ip != ip_address(endpoint.public_ip):
                raise CommandError("The observed IP did not match the assignment. Nothing was saved.")
            secret = protect_proxy_credentials({"route": binding, "username": username, "password": password})
        except (BrokerConfigurationError, requests.RequestException, ValueError):
            raise CommandError("Proxy verification failed. Check encrypted credential key, proxy credentials and HTTPS settings.") from None
        with transaction.atomic():
            current = assigned_egress_route_for_member(membership.user_id, membership.organization_id)
            if current is None or current.pk != assignment.pk or member_credential_binding(current) != binding:
                raise CommandError("The assignment changed during verification. Nothing was saved.")
            LocalMemberAuthEgressCredential.objects.update_or_create(
                assignment=current, defaults={"credential_encrypted": secret, "verified_at": timezone.now()},
            )
        self.stdout.write(self.style.SUCCESS("Assigned IP matched. Local authentication/read-only route enrolled. No broker contact or order."))
