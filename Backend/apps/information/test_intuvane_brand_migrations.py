"""Focused checks for brand-only data changes and preservation of tenant/history."""
from importlib import import_module
from types import SimpleNamespace

from django.apps import apps
from django.db import connection
from django.test import TestCase

from apps.brokers.models import Broker
from apps.information.models import InformationPage
from apps.organizations.models import Organization


class IntuvaneBrandMigrationTests(TestCase):
    def test_platform_about_page_creates_version_preserving_history_and_links(self):
        old = InformationPage.objects.create(
            slug="about-us", title="WiseInvestor", summary="About WiseInvestor",
            content_blocks=[
                {"type": "paragraph", "text": "Welcome to WiseInvestor"},
                {"type": "link", "label": "WiseInvestor link", "url": "https://wiseinvestor.example/"},
            ],
        )
        old.publish_as_current()
        migration = import_module("apps.information.migrations.0003_intuvane_about_us")
        migration.rename_about_us(apps, SimpleNamespace(connection=connection))
        migration.rename_about_us(apps, SimpleNamespace(connection=connection))
        old.refresh_from_db()
        new = InformationPage.objects.get(slug="about-us", organization__isnull=True, is_current=True)
        self.assertEqual(old.title, "WiseInvestor")
        self.assertFalse(old.is_current)
        self.assertEqual(new.version, old.version + 1)
        self.assertEqual(new.title, "Intuvane")
        self.assertEqual(new.content_blocks[0]["text"], "Welcome to Intuvane")
        self.assertEqual(new.content_blocks[1]["url"], "https://wiseinvestor.example/")

    def test_platform_org_and_exact_catalog_copy_only(self):
        tenant = Organization.objects.create(name="WiseInvestor Tenant", slug="brand-tenant", code="BRAND")
        platform = Organization.objects.create(name="WiseInvestor SuperAdmin", slug="superadmin", code="SUPERADMIN", is_platform_org=True)
        broker = Broker.objects.create(
            organization=tenant, broker_code="DHAN", broker_name="Dhan",
            configuration={"setup_fields": [
                {"help_text": "Friendly label shown in your WiseInvestor account list."},
                {"help_text": "Custom wording", "key": "custom"},
            ]},
        )
        import_module("apps.organizations.migrations.0016_intuvane_platform_brand").rename_platform(apps, SimpleNamespace(connection=connection))
        import_module("apps.brokers.migrations.0007_intuvane_catalog_copy").rename_catalog_copy(apps, SimpleNamespace(connection=connection))
        tenant.refresh_from_db()
        platform.refresh_from_db()
        broker.refresh_from_db()
        self.assertEqual(tenant.name, "WiseInvestor Tenant")
        self.assertEqual(platform.name, "Intuvane SuperAdmin")
        self.assertEqual(broker.configuration["setup_fields"][0]["help_text"], "Friendly label shown in your Intuvane account list.")
        self.assertEqual(broker.configuration["setup_fields"][1]["help_text"], "Custom wording")
