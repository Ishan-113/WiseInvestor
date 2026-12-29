"""Business logic services for authentication, OTP flows, Google OAuth2, and RBAC."""
import logging
import re
import secrets

from django.conf import settings
from django.core.cache import cache
from django.utils.crypto import constant_time_compare
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import update_last_login
from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from google.auth.exceptions import GoogleAuthError
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken,
)
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.constants import DEFAULT_ROLE_DESCRIPTIONS, OTPPurpose
from apps.accounts import local_login_delivery
from apps.accounts.models import AuthProvider, Role, User, UserRole
from apps.accounts.identity import find_identity, identity_candidates, otp_identity
from apps.accounts.otp import create_otp, invalidate_otp, verify_otp
from apps.accounts.tasks import send_otp_email_task
from apps.accounts.session_tokens import SessionRefreshToken
from common.exceptions import (
    AuthenticationFailedError,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
    WiseInvestorError,
)
from common.permissions import clear_user_role_cache, get_user_roles
from common.utilities import mask_email

logger = logging.getLogger(__name__)

# Pre-computed dummy hash used to prevent user-enumeration via password timing.
_DUMMY_PASSWORD_HASH = make_password("wiseinvestor-timing-mitigation-secret")
_ORG_SLUG_RE = re.compile(r"^[-a-zA-Z0-9_]+$")


def _normalize_email(email: str) -> str:
    return User.objects.normalize_email(email)


def _extract_request_header(request, header_name: str, meta_name: str) -> tuple[bool, str]:
    if request is None:
        return False, ""
    headers = getattr(request, "headers", None)
    if headers is not None and header_name in headers:
        return True, str(headers.get(header_name) or "").strip()
    meta = getattr(request, "META", None) or {}
    if meta_name in meta:
        return True, str(meta.get(meta_name) or "").strip()
    return False, ""


def resolve_auth_organization(
    *,
    request=None,
    organization_slug: str | None = None,
    organization_id: int | None = None,
    required: bool = False,
):
    """
    Resolve and validate a non-platform Organization from request headers
    (`X-Organization-ID`, `X-Organization-Slug`) and/or validated payload args.
    """
    from apps.organizations.models import Organization

    has_id_header, raw_header_id = _extract_request_header(
        request, "X-Organization-ID", "HTTP_X_ORGANIZATION_ID"
    )
    has_slug_header, raw_header_slug = _extract_request_header(
        request, "X-Organization-Slug", "HTTP_X_ORGANIZATION_SLUG"
    )

    header_id: int | None = None
    if has_id_header:
        if not raw_header_id:
            raise ValidationError(
                message="Organization ID cannot be empty.",
                code="INVALID_ORGANIZATION_ID",
            )
        try:
            header_id = int(raw_header_id)
            if header_id <= 0:
                raise ValueError
        except (TypeError, ValueError) as exc:
            raise ValidationError(
                message="Organization ID must be a positive integer.",
                code="INVALID_ORGANIZATION_ID",
            ) from exc

    header_slug = ""
    if has_slug_header:
        if not raw_header_slug or not _ORG_SLUG_RE.match(raw_header_slug):
            raise ValidationError(
                message="Invalid organization slug.",
                code="INVALID_ORGANIZATION_SLUG",
            )
        header_slug = raw_header_slug

    body_slug = (organization_slug or "").strip()
    if body_slug and not _ORG_SLUG_RE.match(body_slug):
        raise ValidationError(
            message="Invalid organization slug.",
            code="INVALID_ORGANIZATION_SLUG",
        )

    if (
        header_id is not None
        and organization_id is not None
        and header_id != organization_id
    ):
        raise ValidationError(
            message="Organization context mismatch.",
            code="ORGANIZATION_MISMATCH",
        )
    if header_slug and body_slug and header_slug != body_slug:
        raise ValidationError(
            message="Organization context mismatch.",
            code="ORGANIZATION_MISMATCH",
        )

    eff_id = organization_id if organization_id is not None else header_id
    eff_slug = body_slug or header_slug

    if not eff_slug and eff_id is None:
        if required:
            raise ValidationError(
                message="Organization selection is required.",
                code="ORGANIZATION_CONTEXT_REQUIRED",
            )
        return None

    if eff_id is not None:
        org = Organization.objects.filter(id=eff_id, is_platform_org=False).first()
        if org is None:
            raise NotFoundError("Organization not found.", code="ORGANIZATION_NOT_FOUND")
        if eff_slug and org.slug != eff_slug:
            raise ValidationError(
                message="Organization ID and slug do not match.",
                code="ORGANIZATION_MISMATCH",
            )
    else:
        org = Organization.objects.filter(slug=eff_slug, is_platform_org=False).first()
        if org is None:
            raise NotFoundError("Organization not found.", code="ORGANIZATION_NOT_FOUND")

    if not org.is_active:
        raise PermissionDeniedError(
            message="This organization is currently inactive.",
            code="ORGANIZATION_INACTIVE",
        )
    return org


def _resolve_login_organization(
    *,
    request=None,
    organization_slug: str | None = None,
    organization_id: int | None = None,
):
    return resolve_auth_organization(
        request=request,
        organization_slug=organization_slug,
        organization_id=organization_id,
        required=False,
    )


def _validate_user_organization_membership(
    *,
    user: User,
    request=None,
    organization_slug: str | None = None,
    organization_id: int | None = None,
) -> None:
    from apps.organizations.models import OrganizationMembership

    org = resolve_auth_organization(
        request=request,
        organization_slug=organization_slug,
        organization_id=organization_id,
        required=False,
    )
    if org is None:
        return

    has_membership = OrganizationMembership.objects.filter(
        organization=org,
        user=user,
        is_active=True,
    ).exists()
    if not has_membership:
        raise PermissionDeniedError(
            message="You do not belong to the requested organization.",
            code="ORGANIZATION_ACCESS_DENIED",
        )


def _otp_recipient_name(user):
    if user.account_organization_id:
        from apps.organizations.models import Organization
        org_name = Organization.objects.filter(pk=user.account_organization_id).values_list("name", flat=True).first()
        if org_name:
            return f"{user.first_name} ({org_name})"
    return user.first_name


def _dispatch_otp_email(email: str, otp: str, purpose: str, user_name: str) -> None:
    """Enqueue OTP email via Celery task."""
    send_otp_email_task.delay(
        email=email,
        otp=otp,
        purpose=purpose,
        user_name=user_name,
    )


def ensure_default_role(role_name: str) -> Role:
    """Fetch or create a canonical RBAC role record."""
    role, _ = Role.objects.get_or_create(
        role_name=role_name,
        defaults={"description": DEFAULT_ROLE_DESCRIPTIONS.get(role_name, "")},
    )
    return role


def assign_role(
    user: User, role_name: str, assigned_by: User | None = None
) -> UserRole:
    """Assign an RBAC role to `user` idempotently."""
    role = ensure_default_role(role_name)
    user_role, _ = UserRole.objects.get_or_create(
        user=user,
        role=role,
        defaults={"assigned_by": assigned_by},
    )
    clear_user_role_cache(user)
    return user_role


def revoke_role(user: User, role_name: str) -> bool:
    """Revoke an RBAC role from `user`. Prevents removing a user's last role if desired."""
    deleted_count, _ = UserRole.objects.filter(
        user=user, role__role_name=role_name
    ).delete()
    clear_user_role_cache(user)
    return deleted_count > 0


def issue_tokens_for_user(user: User) -> dict[str, str]:
    """Generate JWT refresh & access tokens enriched with non-sensitive claims."""
    refresh = SessionRefreshToken.for_user(user)
    refresh["email"] = user.email
    refresh["roles"] = sorted(get_user_roles(user))
    update_last_login(None, user)
    return {
        "access": str(refresh.access_token),
        "refresh": str(refresh),
    }


def blacklist_all_user_tokens(user: User) -> None:
    """Blacklist all outstanding refresh tokens belonging to `user`."""
    tokens = OutstandingToken.objects.filter(user=user)
    for outstanding in tokens:
        BlacklistedToken.objects.get_or_create(token=outstanding)


def _ensure_public_registration_membership(
    *, user: User, organization
) -> None:
    """
    Idempotently associate `user` with `organization` using the normal
    `ORG_MEMBER` membership role without overwriting existing staff/admin roles
    or creating duplicate memberships.
    """
    from apps.organizations.models import OrganizationMembership
    from apps.organizations.services import add_or_update_member

    existing = (
        OrganizationMembership.objects.select_related("role")
        .filter(organization=organization, user=user)
        .first()
    )
    if existing is not None:
        if not existing.is_active:
            existing.is_active = True
            existing.save(update_fields=["is_active", "updated_at"])
        return

    has_default = OrganizationMembership.objects.filter(
        user=user, is_default=True
    ).exists()
    add_or_update_member(
        organization=organization,
        user=user,
        role_name=Role.RoleName.ORG_MEMBER,
        is_active=True,
        is_default=not has_default,
    )


def register_user(
    *,
    first_name: str,
    last_name: str = "",
    email: str,
    password: str,
    mobile: str | None = None,
    request=None,
    organization=None,
    organization_slug: str | None = None,
    organization_id: int | None = None,
) -> tuple[User, int]:
    """
    Create an unverified user account, assign the default `USER` global role,
    atomically create an active `OrganizationMembership` for the validated
    organization context, store a hashed OTP in Redis, and send it via email.
    """
    resolved_org = organization or resolve_auth_organization(
        request=request,
        organization_slug=organization_slug,
        organization_id=organization_id,
        required=True,
    )

    normalized_email = _normalize_email(email)
    cleaned_mobile = mobile.strip() if mobile else None

    from apps.organizations.models import OrganizationMembership

    with transaction.atomic():
        user = find_identity(organization=resolved_org, queryset=User.objects.select_for_update(), email__iexact=normalized_email)
        if user is not None:
            if user.is_verified:
                raise ConflictError(
                    message="An account with this email already exists.",
                    code="EMAIL_ALREADY_REGISTERED",
                )
            memberships = OrganizationMembership.objects.filter(user=user)
            if (
                user.is_active or user.is_staff or user.is_superuser or user.last_login
                or user.auth_provider != AuthProvider.EMAIL or user.google_sub
                or user.user_roles.exclude(role__role_name=Role.RoleName.USER).exists()
                or not memberships.filter(
                    organization=resolved_org, role__role_name=Role.RoleName.ORG_MEMBER,
                    is_active=True,
                ).exists()
                or memberships.exclude(organization=resolved_org).exists()
            ):
                raise ConflictError(
                    message="This account can't be restarted here. Contact support if you need help.",
                    code="ACCOUNT_PENDING_VERIFICATION",
                )

        mobile_matches = identity_candidates(organization=resolved_org, mobile=cleaned_mobile)
        if user is not None:
            mobile_matches = mobile_matches.exclude(pk=user.pk)
        if cleaned_mobile and mobile_matches.exists():
            raise ConflictError(
                message="An account with this mobile number already exists.",
                code="MOBILE_ALREADY_REGISTERED",
            )

        if user is None:
            user = User(email=normalized_email, account_organization_id=resolved_org.pk, is_active=False, is_verified=False,
                        auth_provider=AuthProvider.EMAIL)
        user.first_name = first_name.strip()
        user.last_name = last_name.strip()
        user.mobile = cleaned_mobile
        validate_password(password, user=user)
        user.set_password(password)
        user.save()
        assign_role(user, Role.RoleName.USER)
        _ensure_public_registration_membership(user=user, organization=resolved_org)
        OrganizationMembership.objects.filter(
            user=user, organization=resolved_org, signup_plan="",
        ).update(signup_plan=OrganizationMembership.SignupPlan.PENDING)
        otp_code, expiry_seconds = create_otp(otp_identity(user), OTPPurpose.REGISTER_VERIFY)
        transaction.on_commit(
            lambda: _dispatch_otp_email(
                email=user.email,
                otp=otp_code,
                purpose=OTPPurpose.REGISTER_VERIFY,
                user_name=_otp_recipient_name(user),
            )
        )

    logger.info(
        "Registered new unverified user %s in organization %s",
        mask_email(user.email),
        resolved_org.slug,
    )
    return user, expiry_seconds


@transaction.atomic
def verify_registration_or_login_otp(
    *,
    email: str,
    otp: str,
    purpose: str = OTPPurpose.REGISTER_VERIFY,
    request=None,
    organization_slug: str | None = None,
    organization_id: int | None = None,
) -> tuple[User, dict[str, str]]:
    """
    Verify OTP for `REGISTER_VERIFY` (activating/verifying user) or `LOGIN_OTP`,
    then return the user and JWT token pair.
    """
    from apps.organizations.models import OrganizationMembership

    if purpose != OTPPurpose.REGISTER_VERIFY:
        raise ValidationError(
            message="Use the verification endpoint for this code.",
            code="INVALID_OTP_PURPOSE",
        )

    requested_org = resolve_auth_organization(
        request=request,
        organization_slug=organization_slug,
        organization_id=organization_id,
        required=False,
    )

    normalized_email = _normalize_email(email)
    user = find_identity(organization=requested_org, queryset=User.objects.select_for_update(), email__iexact=normalized_email)

    if purpose == OTPPurpose.REGISTER_VERIFY and user is not None:
        if user.is_verified and not user.is_active:
            raise PermissionDeniedError(
                message="Your account has been disabled. Please contact support.",
                code="ACCOUNT_DISABLED",
            )
        if user.is_verified:
            raise ConflictError(
                message="Account is already verified. Please log in.",
                code="ALREADY_VERIFIED",
            )

    if user is None:
        if requested_org is not None:
            raise PermissionDeniedError(message="Account does not exist.", code="ORGANIZATION_ACCESS_DENIED")
        raise NotFoundError(
            message="Account not found.",
            code="ACCOUNT_NOT_FOUND",
        )
    verify_otp(otp_identity(user), purpose, otp)

    if purpose == OTPPurpose.REGISTER_VERIFY:
        with transaction.atomic():
            if requested_org is not None:
                belongs_to_requested = OrganizationMembership.objects.filter(
                    organization=requested_org,
                    user=user,
                ).exists()
                belongs_to_other = (
                    OrganizationMembership.objects.filter(user=user)
                    .exclude(organization=requested_org)
                    .exists()
                )
                if not belongs_to_requested and belongs_to_other:
                    raise PermissionDeniedError(
                        message="You do not belong to the requested organization.",
                        code="ORGANIZATION_ACCESS_DENIED",
                    )

            user.is_verified = True
            user.is_active = True
            user.save(update_fields=["is_verified", "is_active", "updated_at"])
            # Idempotently guarantee the default USER role survives the OTP
            # activation step, including accounts created before this fix.
            assign_role(user, Role.RoleName.USER)

            if requested_org is not None:
                _ensure_public_registration_membership(
                    user=user,
                    organization=requested_org,
                )

    tokens = issue_tokens_for_user(user)
    logger.info(
        "OTP verified (purpose=%s) for %s", purpose, mask_email(user.email)
    )
    return user, tokens


def resend_otp(*, email: str, purpose: str, request=None) -> int:
    """
    Resend OTP subject to the 60-second Redis cooldown.
    Uses anti-enumeration behavior for `LOGIN_OTP` and `PASSWORD_RESET`.
    """
    normalized_email = _normalize_email(email)
    expiry_seconds = int(getattr(settings, "OTP_EXPIRY_SECONDS", 300))
    org = resolve_auth_organization(request=request)
    user = find_identity(organization=org, email__iexact=normalized_email)

    if purpose == OTPPurpose.REGISTER_VERIFY:
        if user is None:
            # Avoid revealing whether an email is unregistered during resend
            return expiry_seconds
        if user.is_verified and user.is_active:
            raise ConflictError(
                message="Account is already verified. Please log in.",
                code="ALREADY_VERIFIED",
            )
        if user.is_verified and not user.is_active:
            raise PermissionDeniedError(
                message="Your account has been disabled. Please contact support.",
                code="ACCOUNT_DISABLED",
            )
    else:
        if user is None or not user.is_verified or not user.is_active:
            return expiry_seconds

    otp_code, expiry_seconds = create_otp(otp_identity(user), purpose)
    _dispatch_otp_email(
        email=user.email,
        otp=otp_code,
        purpose=purpose,
        user_name=_otp_recipient_name(user),
    )
    return expiry_seconds


def login_with_password(
    *,
    email: str,
    password: str,
    request=None,
    organization_slug: str | None = None,
    organization_id: int | None = None,
) -> dict:
    """
    Authenticate user with email & password, rejecting unverified or disabled accounts.
    When an organization context is provided, also enforces active organization membership.
    """
    normalized_email = _normalize_email(email)
    org = resolve_auth_organization(request=request, organization_slug=organization_slug, organization_id=organization_id)
    user = find_identity(organization=org, email__iexact=normalized_email)

    if user is None:
        # Constant-time dummy check
        from django.contrib.auth.hashers import check_password

        check_password(password, _DUMMY_PASSWORD_HASH)
        if org is not None:
            raise PermissionDeniedError(message="Account does not exist.", code="ORGANIZATION_ACCESS_DENIED")
        raise AuthenticationFailedError(
            message="Invalid email or password.",
            code="INVALID_CREDENTIALS",
        )

    if not user.has_usable_password() or not user.check_password(password):
        raise AuthenticationFailedError(
            message="Invalid email or password.",
            code="INVALID_CREDENTIALS",
        )

    if not user.is_verified:
        raise PermissionDeniedError(
            message=(
                "Email is not verified. Please verify your account using the OTP "
                "sent to your email."
            ),
            code="EMAIL_NOT_VERIFIED",
        )

    if not user.is_active:
        raise PermissionDeniedError(
            message="Your account has been disabled. Please contact support.",
            code="ACCOUNT_DISABLED",
        )

    _validate_user_organization_membership(
        user=user,
        request=request,
        organization_slug=organization_slug,
        organization_id=organization_id,
    )

    org = resolve_auth_organization(
        request=request, organization_slug=organization_slug, organization_id=organization_id,
    )
    challenge = secrets.token_urlsafe(32)
    return _send_login_challenge(user, org.pk if org else None, challenge)


def _send_login_challenge(user, org_id, challenge):
    background = local_login_delivery.enabled()
    if background:
        # Reserve before creating a code: overloaded mail never consumes cooldown.
        local_login_delivery.reserve()
    try:
        code, expiry = create_otp(otp_identity(user), OTPPurpose.LOGIN_OTP, binding=challenge)
        cache.set(
            f"wiseinvestor:login-challenge:{challenge}",
            (user.pk, org_id, user.get_session_auth_hash()),
            timeout=expiry,
        )
        if background:
            local_login_delivery.submit(
                email=user.email, otp=code, challenge=challenge,
                user_name=_otp_recipient_name(user), expiry=expiry, identity=otp_identity(user),
            )
        else:
            _dispatch_otp_email(user.email, code, OTPPurpose.LOGIN_OTP, _otp_recipient_name(user))
    except Exception:
        if background:
            local_login_delivery.release()
        raise
    return {
        "challenge": challenge, "otp_expires_in_seconds": expiry,
        "delivery_status": "queued" if background else "requested",
    }


def _check_login_challenge(*, email, challenge, request=None,
                           organization_slug=None, organization_id=None):
    state = cache.get(f"wiseinvestor:login-challenge:{challenge}")
    user = User.objects.filter(pk=state[0], email__iexact=_normalize_email(email)).first() if state else None
    if (not state or not user or not user.is_active or not user.is_verified
            or user.pk != state[0]
            or not constant_time_compare(user.get_session_auth_hash(), state[2])):
        raise AuthenticationFailedError(
            message="This sign-in attempt has expired. Sign in again.",
            code="LOGIN_CHALLENGE_EXPIRED",
        )
    org = resolve_auth_organization(
        request=request, organization_slug=organization_slug, organization_id=organization_id,
    )
    if (org.pk if org is not None else None) != state[1]:
        raise PermissionDeniedError(
            message="Sign in again for the selected organization.",
            code="ORGANIZATION_MISMATCH",
        )
    _validate_user_organization_membership(user=user, organization_id=state[1])
    return user, state[1]


def request_login_otp(*, challenge, **kwargs):
    """Resend only for a valid password-verified challenge."""
    user, org_id = _check_login_challenge(challenge=challenge, **kwargs)
    return _send_login_challenge(user, org_id, challenge)


def login_otp_delivery_status(*, challenge, **kwargs):
    """Only the active password-verified challenge can poll its mail status."""
    _check_login_challenge(challenge=challenge, **kwargs)
    return local_login_delivery.status(challenge)


def verify_login_otp(*, otp, challenge, **kwargs):
    user, _ = _check_login_challenge(challenge=challenge, **kwargs)
    verify_otp(otp_identity(user), OTPPurpose.LOGIN_OTP, otp, binding=challenge)
    cache.delete(f"wiseinvestor:login-challenge:{challenge}")
    return user, issue_tokens_for_user(user)


def authenticate_with_google(
    *,
    raw_id_token: str,
    request=None,
    organization_slug: str | None = None,
    organization_id: int | None = None,
) -> tuple[User, dict[str, str], bool]:
    """
    Verify a Google ID token from the client, link or create the User account
    with `is_verified=True`, and issue WiseInvestor JWT tokens.
    """
    requested_org = resolve_auth_organization(
        request=request,
        organization_slug=organization_slug,
        organization_id=organization_id,
        required=False,
    )
    allowed_client_ids = getattr(settings, "GOOGLE_OAUTH_CLIENT_IDS", []) or []
    if not allowed_client_ids:
        raise WiseInvestorError(
            message="Google Sign-In is not configured on the server.",
            code="GOOGLE_OAUTH_NOT_CONFIGURED",
            status_code=503,
        )

    try:
        id_info = google_id_token.verify_oauth2_token(
            raw_id_token,
            google_requests.Request(),
            audience=None,
        )
    except (ValueError, GoogleAuthError) as exc:
        logger.warning("Google ID token verification failed: %s", exc)
        raise AuthenticationFailedError(
            message="Invalid or expired Google ID token.",
            code="INVALID_GOOGLE_TOKEN",
        ) from exc

    if id_info.get("aud") not in allowed_client_ids:
        raise AuthenticationFailedError(
            message="Google token audience mismatch.",
            code="INVALID_GOOGLE_AUDIENCE",
        )

    if id_info.get("iss") not in (
        "accounts.google.com",
        "https://accounts.google.com",
    ):
        raise AuthenticationFailedError(
            message="Invalid Google token issuer.",
            code="INVALID_GOOGLE_ISSUER",
        )

    if id_info.get("email_verified") is not True:
        raise AuthenticationFailedError(
            message="Google account email is not verified.",
            code="GOOGLE_EMAIL_UNVERIFIED",
        )

    google_sub = id_info.get("sub")
    email = id_info.get("email")
    if not google_sub or not email:
        raise AuthenticationFailedError(
            message="Google token is missing required identity claims.",
            code="INVALID_GOOGLE_CLAIMS",
        )

    normalized_email = _normalize_email(email)
    first_name = (id_info.get("given_name") or normalized_email.split("@")[0])[:100]
    last_name = (id_info.get("family_name") or "")[:100]

    created = False
    with transaction.atomic():
        user = find_identity(organization=requested_org, google_sub=google_sub)
        if user is None:
            user = find_identity(organization=requested_org, email__iexact=normalized_email)

        if user is None and requested_org is None and User.objects.filter(email__iexact=normalized_email).exists():
            raise PermissionDeniedError(message="Sign in through your organization portal.", code="ORGANIZATION_CONTEXT_REQUIRED")
        if user is not None:
            if user.is_verified and not user.is_active:
                raise PermissionDeniedError(
                    message="Your account has been disabled. Please contact support.",
                    code="ACCOUNT_DISABLED",
                )

            fields_to_update: list[str] = []
            if not user.google_sub:
                user.google_sub = google_sub
                fields_to_update.append("google_sub")

            if not user.is_verified:
                # Reclaim unverified email squat safely via verified Google identity
                user.is_verified = True
                user.is_active = True
                user.auth_provider = AuthProvider.GOOGLE
                user.set_unusable_password()
                fields_to_update.extend(
                    ["is_verified", "is_active", "auth_provider", "password"]
                )
                invalidate_otp(otp_identity(user), OTPPurpose.REGISTER_VERIFY)

            if not user.first_name and first_name:
                user.first_name = first_name
                fields_to_update.append("first_name")

            if fields_to_update:
                fields_to_update.append("updated_at")
                user.save(update_fields=list(dict.fromkeys(fields_to_update)))

            assign_role(user, Role.RoleName.USER)
        else:
            user = User.objects.create_user(
                email=normalized_email,
                account_organization_id=requested_org.pk if requested_org else None,
                password=None,
                first_name=first_name,
                last_name=last_name,
                is_active=True,
                is_verified=True,
                auth_provider=AuthProvider.GOOGLE,
                google_sub=google_sub,
            )
            assign_role(user, Role.RoleName.USER)
            if requested_org is not None:
                _ensure_public_registration_membership(
                    user=user,
                    organization=requested_org,
                )
            created = True

        _validate_user_organization_membership(
            user=user,
            request=request,
            organization_slug=organization_slug,
            organization_id=organization_id,
        )

    tokens = issue_tokens_for_user(user)
    logger.info(
        "Google OAuth login succeeded for %s (created=%s)",
        mask_email(user.email),
        created,
    )
    return user, tokens, created


def request_password_reset(*, email: str, request=None) -> int:
    """Issue a `PASSWORD_RESET` OTP via Gmail SMTP for active verified accounts."""
    normalized_email = _normalize_email(email)
    expiry_seconds = int(getattr(settings, "OTP_EXPIRY_SECONDS", 300))
    org = resolve_auth_organization(request=request)
    user = find_identity(organization=org, email__iexact=normalized_email)

    if user is not None and user.is_verified and user.is_active:
        otp_code, expiry_seconds = create_otp(
            otp_identity(user), OTPPurpose.PASSWORD_RESET
        )
        _dispatch_otp_email(
            email=user.email,
            otp=otp_code,
            purpose=OTPPurpose.PASSWORD_RESET,
            user_name=_otp_recipient_name(user),
        )

    return expiry_seconds


def confirm_password_reset(*, email: str, otp: str, new_password: str, request=None) -> None:
    """
    Verify `PASSWORD_RESET` OTP, update password, and revoke existing refresh tokens.
    """
    normalized_email = _normalize_email(email)
    org = resolve_auth_organization(request=request)
    with transaction.atomic():
        user = find_identity(
            organization=org,
            queryset=User.objects.select_for_update(),
            email__iexact=normalized_email,
        )
        if user is None or not user.is_verified or not user.is_active:
            raise ValidationError(
                message="Invalid or expired OTP.",
                code="INVALID_OTP",
            )

        # Never disclose account-specific password validation before OTP proof.
        # If the policy rejects the password, leave the valid OTP unconsumed.
        verify_otp(
            otp_identity(user), OTPPurpose.PASSWORD_RESET, otp,
            before_consume=lambda: validate_password(new_password, user=user),
        )
        user.set_password(new_password)
        user.save(update_fields=["password", "updated_at"])
        blacklist_all_user_tokens(user)

    logger.info("Password reset completed for %s", mask_email(user.email))


def change_password(
    *, user: User, current_password: str, new_password: str
) -> None:
    """Change password for an authenticated user and revoke existing refresh tokens."""
    if user.has_usable_password() and not user.check_password(current_password):
        raise AuthenticationFailedError(
            message="Current password is incorrect.",
            code="INVALID_CURRENT_PASSWORD",
        )

    validate_password(new_password, user=user)
    with transaction.atomic():
        user.set_password(new_password)
        user.save(update_fields=["password", "updated_at"])
        blacklist_all_user_tokens(user)

    logger.info("Password changed for %s", mask_email(user.email))


def logout_user(*, refresh_token_str: str) -> None:
    """Blacklist the provided JWT refresh token."""
    try:
        token = RefreshToken(refresh_token_str)
        token.blacklist()
    except TokenError as exc:
        raise ValidationError(
            message="Refresh token is invalid or already blacklisted.",
            code="INVALID_REFRESH_TOKEN",
        ) from exc
