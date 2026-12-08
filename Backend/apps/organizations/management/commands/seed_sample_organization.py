"""Management command to create the SuperAdmin org, sample org, dedicated org admin, and tag masters."""
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.accounts.models import Role, User
from apps.audit.models import AdminAuditLog
from apps.brokers.models import Broker
from apps.configuration.models import RiskDisclosure, SystemSetting
from apps.instruments.models import Exchange, Instrument
from apps.organizations.models import Organization, OrganizationMembership
from apps.organizations.services import (
    _get_or_create_org_user,
    add_or_update_member,
    create_organization,
)
from apps.recommendations.models import Recommendation
from apps.research.models import ResearchArticle
from apps.subscriptions.models import SubscriptionPlan
from common.permissions import get_global_user_roles


class Command(BaseCommand):
    help = "Create SuperAdmin organization, sample organization with dedicated admin, and tag all existing masters."

    def add_arguments(self, parser):
        parser.add_argument(
            "--name", default="WiseInvestor Demo Org", help="Sample organization name"
        )
        parser.add_argument(
            "--code", default="WISEINV", help="Sample organization code"
        )

    @transaction.atomic
    def handle(self, *args, **options):
        code = options["code"].strip().upper()
        name = options["name"].strip()

        super_admin = (
            User.objects.filter(is_superuser=True).order_by("id").first()
            or User.objects.order_by("id").first()
        )

        # 1. Ensure Platform SuperAdmin Organization exists
        super_org = Organization.objects.filter(code__iexact="SUPERADMIN").first()
        if super_org is None:
            super_org = create_organization(
                name="WiseInvestor SuperAdmin",
                code="SUPERADMIN",
                slug="superadmin",
                created_by=super_admin,
                contact_email=super_admin.email if super_admin else "",
                description="Platform SuperAdmin organization managing all tenant organizations.",
                is_platform_org=True,
                admin_user_id=super_admin.id if super_admin else None,
            )
            self.stdout.write(
                self.style.SUCCESS(
                    f"Created SuperAdmin organization: {super_org.name} (id={super_org.id}, code={super_org.code})"
                )
            )
        else:
            if not super_org.is_platform_org:
                super_org.is_platform_org = True
                super_org.save(update_fields=["is_platform_org", "updated_at"])
            if super_admin:
                add_or_update_member(
                    organization=super_org,
                    user=super_admin,
                    role_name=Role.RoleName.ADMIN,
                    invited_by=super_admin,
                    is_active=True,
                    is_default=True,
                )

        # 2. Ensure Sample Tenant Organization exists with its own dedicated Org Admin
        org = Organization.objects.filter(code__iexact=code).first()
        if org is None:
            org = create_organization(
                name=name,
                code=code,
                created_by=super_admin,
                contact_email="demo.admin@wiseinvestor.in",
                description="Sample default organization with all existing masters tagged.",
                admin_email="demo.admin@wiseinvestor.in",
                admin_password="DemoOrgAdmin!123",
                admin_first_name="Demo Org",
                admin_last_name="Admin",
            )
            self.stdout.write(
                self.style.SUCCESS(
                    f"Created sample organization: {org.name} (id={org.id}, code={org.code})"
                )
            )
        else:
            demo_admin, _ = _get_or_create_org_user(
                email="demo.admin@wiseinvestor.in",
                password="DemoOrgAdmin!123",
                first_name="Demo Org",
                last_name="Admin",
                is_staff=True,
            )
            add_or_update_member(
                organization=org,
                user=demo_admin,
                role_name=Role.RoleName.ADMIN,
                invited_by=super_admin,
                is_active=True,
                is_default=True,
            )
            self.stdout.write(
                f"Using existing organization: {org.name} (id={org.id}, code={org.code})"
            )

        # Tag existing non-superuser users into sample org if not already members
        users_tagged = 0
        for user in User.objects.filter(is_superuser=False).order_by("id"):
            global_roles = get_global_user_roles(user)
            if Role.RoleName.ADMIN in global_roles:
                role_name = Role.RoleName.ADMIN
            elif Role.RoleName.RESEARCH_ANALYST in global_roles:
                role_name = Role.RoleName.RESEARCH_ANALYST
            elif Role.RoleName.SUPPORT in global_roles:
                role_name = Role.RoleName.SUPPORT
            else:
                role_name = Role.RoleName.USER

            if OrganizationMembership.objects.filter(organization=org, user=user).exists():
                continue
            has_default = OrganizationMembership.objects.filter(
                user=user, is_default=True
            ).exists()
            _, created = add_or_update_member(
                organization=org,
                user=user,
                role_name=role_name,
                invited_by=super_admin,
                is_active=user.is_active,
                is_default=True if not has_default else None,
            )
            if created:
                users_tagged += 1

        # Tag all existing unscoped master records to the sample organization
        brokers_updated = 0
        for broker in Broker.objects.filter(organization__isnull=True):
            if not Broker.objects.filter(
                organization=org, broker_code=broker.broker_code
            ).exists():
                broker.organization = org
                broker.save(update_fields=["organization"])
                brokers_updated += 1
        exchanges_updated = Exchange.objects.filter(organization__isnull=True).update(
            organization=org
        )
        instruments_updated = Instrument.objects.filter(organization__isnull=True).update(
            organization=org
        )
        plans_updated = SubscriptionPlan.objects.filter(organization__isnull=True).update(
            organization=org
        )
        recommendations_updated = Recommendation.objects.filter(
            organization__isnull=True
        ).update(organization=org)
        research_updated = ResearchArticle.objects.filter(
            organization__isnull=True
        ).update(organization=org)
        audit_updated = AdminAuditLog.objects.filter(organization__isnull=True).update(
            organization=org
        )

        settings_updated = 0
        for setting in SystemSetting.objects.filter(organization__isnull=True):
            if not SystemSetting.objects.filter(
                organization=org, setting_key=setting.setting_key
            ).exists():
                setting.organization = org
                setting.save(update_fields=["organization"])
                settings_updated += 1

        disclosures_updated = 0
        for disclosure in RiskDisclosure.objects.filter(organization__isnull=True):
            if not RiskDisclosure.objects.filter(
                organization=org, version=disclosure.version
            ).exists():
                disclosure.organization = org
                disclosure.save(update_fields=["organization"])
                disclosures_updated += 1

        self.stdout.write(
            self.style.SUCCESS(
                "Seed complete -> "
                f"SuperAdminOrg={super_org.code} (id={super_org.id}), "
                f"SampleOrg={org.code} (id={org.id}), "
                f"Users(new memberships): {users_tagged}, "
                f"Brokers: {brokers_updated}, "
                f"Exchanges: {exchanges_updated}, "
                f"Instruments: {instruments_updated}, "
                f"SubscriptionPlans: {plans_updated}, "
                f"SystemSettings: {settings_updated}, "
                f"RiskDisclosures: {disclosures_updated}, "
                f"Recommendations: {recommendations_updated}, "
                f"ResearchArticles: {research_updated}, "
                f"AuditLogs: {audit_updated}"
            )
        )
