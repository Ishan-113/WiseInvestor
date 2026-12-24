"""Business logic for organization lifecycle and multi-tenant memberships."""
import re

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils.text import slugify

from apps.accounts.models import Role, User
from apps.accounts.services import ensure_default_role
from apps.organizations.models import Organization, OrganizationMembership
from common.exceptions import ConflictError, NotFoundError, ValidationError


def generate_organization_code(name_or_slug: str) -> str:
    """Return the same unique optional code for both organization creation forms."""
    candidate = re.sub(r"[^A-Z0-9]", "", name_or_slug.upper())[:24] or "ORG"
    suffix = 1
    code = candidate
    while Organization.objects.filter(code__iexact=code).exists():
        code = f"{candidate[:20]}{suffix}"
        suffix += 1
    return code


def _generate_unique_slug(name: str, requested_slug: str = "") -> str:
    base = slugify(requested_slug or name) or "org"
    candidate = base[:80]
    counter = 1
    while Organization.objects.filter(slug=candidate).exists():
        suffix = f"-{counter}"
        candidate = f"{base[: 80 - len(suffix)]}{suffix}"
        counter += 1
    return candidate


def _get_or_create_org_user(
    *,
    email: str,
    organization=None,
    password: str = "",
    first_name: str = "",
    last_name: str = "",
    is_staff: bool = False,
    allow_invite_without_password: bool = False,
) -> tuple[User, bool]:
    """Fetch an existing user by email or create a verified user when password/invite is allowed."""
    cleaned_email = User.objects.normalize_email(email)
    from apps.accounts.identity import find_identity
    existing = find_identity(organization=organization, email__iexact=cleaned_email)
    if existing is not None:
        if is_staff and not existing.is_staff:
            existing.is_staff = True
            existing.save(update_fields=["is_staff", "updated_at"])
        return existing, False

    if not password and not allow_invite_without_password:
        raise NotFoundError("Initial admin user not found.", code="USER_NOT_FOUND")

    if password:
        try:
            validate_password(password)
        except DjangoValidationError as exc:
            raise ValidationError(
                message="; ".join(exc.messages),
                code="WEAK_PASSWORD",
            ) from exc

    user = User.objects.create_user(
        email=cleaned_email,
        account_organization_id=organization.pk if organization is not None else None,
        password=password or None,
        first_name=(first_name or cleaned_email.split("@")[0]).strip(),
        last_name=(last_name or "").strip(),
        is_verified=True,
        is_active=True,
        is_staff=is_staff,
    )
    ensure_default_role(Role.RoleName.USER)
    from apps.accounts.services import assign_role

    assign_role(user, Role.RoleName.USER)
    return user, True


def provision_default_brokers_for_organization(organization: Organization) -> int:
    """Create the default broker catalog entries for `organization` if missing."""
    from apps.brokers.local_catalog import organization_broker_defaults
    from apps.brokers.models import Broker

    created_count = 0
    for item in organization_broker_defaults(organization):
        _, created = Broker.objects.get_or_create(
            organization=organization,
            broker_code=item["broker_code"],
            defaults={k: v for k, v in item.items() if k != "broker_code"},
        )
        if created:
            created_count += 1
    return created_count


def create_organization(
    *,
    name: str,
    code: str,
    created_by: User,
    slug: str = "",
    contact_email: str = "",
    description: str = "",
    is_platform_org: bool = False,
    settings: dict | None = None,
    admin_user_id: int | None = None,
    admin_email: str | None = None,
    admin_password: str = "",
    admin_first_name: str = "",
    admin_last_name: str = "",
    is_active: bool = True,
    allow_invite_without_password: bool = False,
) -> Organization:
    cleaned_code = code.strip().upper()
    if not cleaned_code:
        raise ValidationError("Organization code is required.", code="INVALID_ORG_CODE")
    if Organization.objects.filter(code__iexact=cleaned_code).exists():
        raise ConflictError(
            f"Organization with code '{cleaned_code}' already exists.",
            code="ORG_CODE_EXISTS",
        )

    final_slug = _generate_unique_slug(name, slug)

    with transaction.atomic():
        initial_admin: User | None = None
        if admin_user_id is not None:
            initial_admin = User.objects.filter(id=admin_user_id).first()
            if initial_admin is None:
                raise NotFoundError("Initial admin user not found.", code="USER_NOT_FOUND")
        org = Organization.objects.create(
            name=name.strip(),
            slug=final_slug,
            code=cleaned_code,
            contact_email=(contact_email or (initial_admin.email if initial_admin else "")).strip().lower(),
            description=(description or "").strip(),
            is_active=is_active,
            is_platform_org=is_platform_org,
            settings=settings or {},
            created_by=created_by,
        )
        if admin_user_id is None and admin_email and admin_email.strip():
            initial_admin, _ = _get_or_create_org_user(
                organization=org, email=admin_email.strip(), password=admin_password,
                first_name=admin_first_name or f"{name.strip()} Admin", last_name=admin_last_name,
                is_staff=True, allow_invite_without_password=allow_invite_without_password,
            )
            if not org.contact_email:
                org.contact_email = initial_admin.email
                org.save(update_fields=["contact_email", "updated_at"])
        if initial_admin is not None:
            add_or_update_member(
                organization=org,
                user=initial_admin,
                role_name=Role.RoleName.ORG_ADMIN,
                invited_by=created_by,
                is_active=True,
                is_default=not OrganizationMembership.objects.filter(
                    user=initial_admin, is_default=True
                ).exists(),
            )
        if not is_platform_org:
            provision_default_brokers_for_organization(org)
    return org


def add_or_update_member(
    *,
    organization: Organization,
    user: User,
    role_name: str,
    invited_by: User | None = None,
    is_active: bool = True,
    is_default: bool | None = None,
) -> tuple[OrganizationMembership, bool]:
    if user.account_organization_id is not None and user.account_organization_id != organization.pk:
        raise ValidationError("This account belongs to another organization.", code="ORGANIZATION_MISMATCH")
    role = ensure_default_role(role_name)
    if role_name in (
        Role.RoleName.ORG_ADMIN,
        Role.RoleName.ADMIN,
        Role.RoleName.RESEARCH_ANALYST,
        Role.RoleName.SUPPORT,
    ):
        if not user.is_staff:
            user.is_staff = True
            user.save(update_fields=["is_staff", "updated_at"])

    with transaction.atomic():
        membership, created = OrganizationMembership.objects.get_or_create(
            organization=organization,
            user=user,
            defaults={
                "role": role,
                "is_active": is_active,
                "is_default": bool(is_default) if is_default is not None else False,
                "invited_by": invited_by,
            },
        )
        if not created:
            membership.role = role
            membership.is_active = is_active
            if is_default is not None:
                membership.is_default = is_default
            membership.save(update_fields=["role", "is_active", "is_default", "updated_at"])

        if membership.is_default:
            OrganizationMembership.objects.filter(user=user).exclude(
                id=membership.id
            ).update(is_default=False)

        sync_user_role_groups(user)

    return membership, created


def sync_user_role_groups(user: User) -> None:
    """
    Synchronize a user's Django auth Groups, UserRole records, and staff/verified flags
    from their active OrganizationMemberships in active organizations.
    """
    from django.contrib.auth.models import Group
    from apps.accounts.models import UserRole
    from apps.organizations.portal_utils import (
        ROLE_GROUP_DEFAULT_PERMISSIONS,
        ensure_role_group,
    )

    active_role_names = list(
        OrganizationMembership.objects.filter(
            user=user,
            is_active=True,
            organization__is_active=True,
        )
        .values_list("role__role_name", flat=True)
        .distinct()
    )

    staff_roles = {
        Role.RoleName.ORG_ADMIN,
        Role.RoleName.ADMIN,
        Role.RoleName.RESEARCH_ANALYST,
        Role.RoleName.SUPPORT,
    }
    if any(r in staff_roles for r in active_role_names):
        changed = []
        if not user.is_staff:
            user.is_staff = True
            changed.append("is_staff")
        if not user.is_verified:
            user.is_verified = True
            changed.append("is_verified")
        if changed:
            user.save(update_fields=[*changed, "updated_at"])

    role_groups = Group.objects.filter(name__in=ROLE_GROUP_DEFAULT_PERMISSIONS.keys())
    if role_groups.exists():
        user.groups.remove(*role_groups)
    for active_role in active_role_names:
        if active_role in ROLE_GROUP_DEFAULT_PERMISSIONS:
            user.groups.add(ensure_role_group(active_role))

    if active_role_names:
        global_sync_roles = [
            # A tenant ADMIN is never a platform administrator.
            name for name in active_role_names
            if name not in (Role.RoleName.ORG_MEMBER, Role.RoleName.ADMIN, Role.RoleName.SUPER_ADMIN)
        ]
        if global_sync_roles:
            for role in Role.objects.filter(role_name__in=global_sync_roles):
                UserRole.objects.get_or_create(user=user, role=role)


def remove_member(
    *,
    organization: Organization,
    user: User,
    allow_last_admin: bool = False,
) -> None:
    membership = OrganizationMembership.objects.select_related("role").filter(
        organization=organization, user=user
    ).first()
    if membership is None:
        raise NotFoundError(
            "Organization membership not found.", code="MEMBERSHIP_NOT_FOUND"
        )

    if (
        not allow_last_admin
        and membership.is_active
        and membership.role.role_name in (Role.RoleName.ORG_ADMIN, Role.RoleName.ADMIN)
    ):
        other_admins = (
            OrganizationMembership.objects.filter(
                organization=organization,
                role__role_name__in=[Role.RoleName.ORG_ADMIN, Role.RoleName.ADMIN],
                is_active=True,
            )
            .exclude(id=membership.id)
            .exists()
        )
        if not other_admins:
            raise ConflictError(
                message="Cannot remove the last active organization admin.",
                code="LAST_ORG_ADMIN",
            )

    membership.delete()
    sync_user_role_groups(user)


def set_default_organization(user: User, organization: Organization) -> OrganizationMembership:
    membership = OrganizationMembership.objects.select_related("role", "organization").filter(
        user=user,
        organization=organization,
        is_active=True,
        organization__is_active=True,
    ).first()
    if membership is None:
        raise NotFoundError(
            "Active membership for this organization was not found.",
            code="MEMBERSHIP_NOT_FOUND",
        )
    with transaction.atomic():
        OrganizationMembership.objects.filter(user=user).exclude(
            id=membership.id
        ).update(is_default=False)
        if not membership.is_default:
            membership.is_default = True
            membership.save(update_fields=["is_default", "updated_at"])
    return membership
