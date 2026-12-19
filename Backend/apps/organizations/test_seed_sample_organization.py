from django.core.management import call_command
from django.test import TestCase

from apps.accounts.models import User
from apps.organizations.models import Organization


class SeedPrimaryOrganizationTests(TestCase):
    def test_default_seed_creates_ainextech_without_demo_org_or_admin(self):
        call_command("seed_sample_organization")

        self.assertTrue(
            Organization.objects.filter(name="AiNextech", code="1").exists()
        )
        self.assertTrue(
            Organization.objects.filter(
                slug="superadmin", is_platform_org=True
            ).exists()
        )
        self.assertFalse(
            Organization.objects.filter(slug="wiseinvestor-demo-org").exists()
        )
        self.assertFalse(
            User.objects.filter(email__iexact="demo.admin@wiseinvestor.in").exists()
        )
