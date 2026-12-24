"""Idempotently associate an existing user account with an active non-platform organization."""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q

from apps.accounts.models import Role, User
from apps.accounts.services import assign_role
from apps.organizations.models import Organization, OrganizationMembership
from apps.organizations.services import add_or_update_member


ALLOWED_MEMBER_ROLES = (
    Role.RoleName.ORG_MEMBER,
    Role.RoleName.USER,
)


class Command(BaseCommand):
    help = (
        "Safely and idempotently associate an existing user with an active "
        "non-platform organization without modifying unrelated users."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--email",
            required=True,
            help="Exact email address of the existing user account.",
        )
        parser.add_argument(
            "--organization",
            required=True,
            help="Organization slug, code, or name (must be active and non-platform).",
        )
        parser.add_argument(
            "--role",
            default=Role.RoleName.ORG_MEMBER,
            choices=ALLOWED_MEMBER_ROLES,
            help="Organization membership role to assign when creating a missing membership.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Inspect and report what would change without writing to the database.",
        )

    def handle(self, *args, **options):
        email = User.objects.normalize_email(options["email"].strip())
        org_lookup = options["organization"].strip()
        role_name = options["role"]
        dry_run = bool(options["dry_run"])

        if not email:
            raise CommandError("Email cannot be empty.")
        if not org_lookup:
            raise CommandError("Organization identifier cannot be empty.")


        org = (
            Organization.objects.filter(is_platform_org=False)
            .filter(
                Q(slug__iexact=org_lookup)
                | Q(code__iexact=org_lookup)
                | Q(name__iexact=org_lookup)
            )
            .order_by("id")
            .first()
        )
        if org is None:
            raise CommandError(
                f"Active non-platform organization '{org_lookup}' was not found."
            )
        if not org.is_active:
            raise CommandError(
                f"Organization '{org.name}' (slug={org.slug}) is inactive."
            )

        from apps.accounts.identity import find_identity
        user = find_identity(organization=org, email__iexact=email) or find_identity(email__iexact=email, account_organization_id__isnull=True)
        if user is None:
            raise CommandError("No unambiguous eligible account found for this organization.")
        has_user_role = user.user_roles.filter(role__role_name=Role.RoleName.USER).exists()
        existing_membership = (
            OrganizationMembership.objects.select_related("role")
            .filter(organization=org, user=user)
            .first()
        )

        if dry_run:
            self.stdout.write(
                f"[DRY RUN] User={user.email} (id={user.id}, verified={user.is_verified}, active={user.is_active}) | "
                f"Org={org.name} (id={org.id}, slug={org.slug}) | "
                f"has_global_USER={has_user_role} | "
                f"existing_membership={existing_membership.role.role_name if existing_membership else None}"
            )
            return

        with transaction.atomic():
            if not has_user_role:
                assign_role(user, Role.RoleName.USER)

            if existing_membership is not None:
                if not existing_membership.is_active:
                    existing_membership.is_active = True
                    existing_membership.save(update_fields=["is_active", "updated_at"])
                    self.stdout.write(
                        self.style.SUCCESS(
                            f"Reactivated existing membership: {user.email} -> {org.name} ({existing_membership.role.role_name})."
                        )
                    )
                else:
                    self.stdout.write(
                        f"No change: {user.email} is already an active member of {org.name} ({existing_membership.role.role_name})."
                    )
                return

            has_default = OrganizationMembership.objects.filter(
                user=user, is_default=True
            ).exists()
            membership, _ = add_or_update_member(
                organization=org,
                user=user,
                role_name=role_name,
                is_active=True,
                is_default=not has_default,
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"Associated {user.email} with {org.name} (slug={org.slug}, role={membership.role.role_name}, default={membership.is_default})."
            )
        )
