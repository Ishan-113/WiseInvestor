"""API views for organization management and multi-tenant memberships."""
from django.db import transaction
from django.db.models import Count, Q
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.accounts.services import resolve_auth_organization
from apps.audit.services import log_admin_action
from apps.organizations import services
from apps.organizations.ip_allocation import static_ip_status
from apps.organizations.models import Organization, OrganizationMembership
from apps.organizations.serializers import (
    OrganizationCreateSerializer,
    OrganizationMemberUpdateSerializer,
    OrganizationMemberUpsertSerializer,
    OrganizationMembershipSerializer,
    OrganizationSerializer,
    OrganizationUpdateSerializer,
    PublicOrganizationSerializer,
)
from common import api_schema as schema
from common.exceptions import NotFoundError, PermissionDeniedError, ValidationError
from common.pagination import StandardPageNumberPagination
from common.permissions import (
    ORG_ADMIN_ROLES,
    ORG_STAFF_ROLES,
    ROLE_ADMIN,
    ROLE_ORG_ADMIN,
    ROLE_RESEARCH_ANALYST,
    ROLE_SUPPORT,
    IsVerifiedUser,
    is_platform_super_admin,
)
from common.utilities import get_client_ip, success_response


def _get_org_and_authorize(
    user: User, org_id: int, *, allowed_roles: tuple[str, ...]
) -> Organization:
    """
    Fetch `org_id` and verify the caller is either a Platform Super Admin
    or holds one of `allowed_roles` inside that exact organization.
    """
    org = (
        Organization.objects.annotate(
            member_count=Count(
                "memberships", filter=Q(memberships__is_active=True)
            )
        )
        .filter(id=org_id)
        .first()
    )
    if org is None:
        raise NotFoundError("Organization not found.", code="ORGANIZATION_NOT_FOUND")

    if is_platform_super_admin(user):
        return org

    if not org.is_active:
        raise PermissionDeniedError(
            "This organization is currently inactive.", code="ORGANIZATION_INACTIVE"
        )

    membership = (
        OrganizationMembership.objects.select_related("role")
        .filter(organization=org, user=user, is_active=True)
        .first()
    )
    if membership is None or (
        membership.role.role_name not in allowed_roles
        and not (
            membership.role.role_name in ORG_ADMIN_ROLES
            and any(r in ORG_ADMIN_ROLES for r in allowed_roles)
        )
    ):
        raise PermissionDeniedError(
            "You do not have permission to manage this organization.",
            code="ORGANIZATION_ACCESS_DENIED",
        )
    return org


class AdminOrganizationListCreateView(APIView):
    """
    GET: Platform Super Admin lists all organizations; org staff list their own organizations.
    POST: Platform Super Admin creates a new organization.
    """

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Admin - Organizations"],
        summary="List organizations (Super Admin: all; Org Staff: own orgs)",
        responses={200: OrganizationSerializer(many=True)},
    )
    def get(self, request):
        qs = Organization.objects.annotate(
            member_count=Count("memberships", filter=Q(memberships__is_active=True))
        ).order_by("name", "id")
        if not is_platform_super_admin(request.user):
            org_ids = list(
                OrganizationMembership.objects.filter(
                    user=request.user,
                    is_active=True,
                    organization__is_active=True,
                    role__role_name__in=ORG_STAFF_ROLES,
                ).values_list("organization_id", flat=True)
            )
            if not org_ids:
                raise PermissionDeniedError(
                    "Admin or staff organization membership required.",
                    code="PERMISSION_DENIED",
                )
            qs = qs.filter(id__in=org_ids)

        search = request.query_params.get("search")
        if search:
            term = search.strip()
            qs = qs.filter(Q(name__icontains=term) | Q(code__icontains=term))

        is_active = request.query_params.get("is_active")
        if is_active is not None and is_active.strip() != "":
            qs = qs.filter(is_active=is_active.strip().lower() in ("true", "1", "yes"))

        paginator = StandardPageNumberPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response(
            OrganizationSerializer(page, many=True).data
        )

    @extend_schema(
        tags=["Admin - Organizations"],
        summary="Create organization (Platform Super Admin only)",
        request=OrganizationCreateSerializer,
        responses={201: OrganizationSerializer},
    )
    def post(self, request):
        if not is_platform_super_admin(request.user):
            raise PermissionDeniedError(
                "Only a Platform Super Admin can create organizations.",
                code="SUPER_ADMIN_REQUIRED",
            )
        serializer = OrganizationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        org = services.create_organization(
            created_by=request.user,
            **serializer.validated_data,
        )
        log_admin_action(
            actor=request.user,
            organization=org,
            action="ORGANIZATION_CREATE",
            entity_type="Organization",
            entity_id=str(org.id),
            after_data={"name": org.name, "code": org.code, "slug": org.slug},
            ip_address=get_client_ip(request),
        )
        return success_response(
            data=OrganizationSerializer(org).data,
            message="Organization created successfully.",
            status_code=status.HTTP_201_CREATED,
        )


class AdminOrganizationDetailView(APIView):
    """Retrieve or update an organization."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Admin - Organizations"],
        summary="Get organization details",
        responses={200: OrganizationSerializer},
    )
    def get(self, request, org_id: int):
        org = _get_org_and_authorize(
            request.user,
            org_id,
            allowed_roles=(ROLE_ADMIN, ROLE_RESEARCH_ANALYST, ROLE_SUPPORT),
        )
        return success_response(data=OrganizationSerializer(org).data)

    @extend_schema(
        tags=["Admin - Organizations"],
        summary="Update organization (Super Admin or Org Admin)",
        request=OrganizationUpdateSerializer,
        responses={200: OrganizationSerializer},
    )
    def patch(self, request, org_id: int):
        return self._update(request, org_id, partial=True)

    @extend_schema(
        tags=["Admin - Organizations"],
        summary="Update organization (Super Admin or Org Admin)",
        request=OrganizationUpdateSerializer,
        responses={200: OrganizationSerializer},
    )
    def put(self, request, org_id: int):
        return self._update(request, org_id, partial=False)

    def _update(self, request, org_id: int, *, partial: bool):
        org = _get_org_and_authorize(
            request.user, org_id, allowed_roles=(ROLE_ADMIN,)
        )
        before = {
            "name": org.name,
            "contact_email": org.contact_email,
            "is_active": org.is_active,
        }
        serializer = OrganizationUpdateSerializer(org, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)

        if (
            "is_active" in serializer.validated_data
            and serializer.validated_data["is_active"] != org.is_active
            and not is_platform_super_admin(request.user)
        ):
            raise PermissionDeniedError(
                "Only a Platform Super Admin can activate or deactivate an organization.",
                code="SUPER_ADMIN_REQUIRED",
            )

        serializer.save()
        log_admin_action(
            actor=request.user,
            organization=org,
            action="ORGANIZATION_UPDATE",
            entity_type="Organization",
            entity_id=str(org.id),
            before_data=before,
            after_data={
                "name": org.name,
                "contact_email": org.contact_email,
                "is_active": org.is_active,
            },
            ip_address=get_client_ip(request),
        )
        return success_response(
            data=OrganizationSerializer(org).data,
            message="Organization updated.",
        )


class AdminOrganizationMemberListCreateView(APIView):
    """List or add/update members within an organization."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Admin - Organizations"],
        summary="List organization members",
        responses={200: OrganizationMembershipSerializer(many=True)},
    )
    def get(self, request, org_id: int):
        org = _get_org_and_authorize(
            request.user, org_id, allowed_roles=(ROLE_ADMIN, ROLE_SUPPORT)
        )
        qs = (
            OrganizationMembership.objects.filter(organization=org)
            .select_related("user", "role", "organization")
            .order_by("user__email")
        )
        role_filter = request.query_params.get("role")
        if role_filter:
            qs = qs.filter(role__role_name__iexact=role_filter.strip())

        paginator = StandardPageNumberPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response(
            OrganizationMembershipSerializer(page, many=True).data
        )

    @extend_schema(
        tags=["Admin - Organizations"],
        summary="Add or update a member in an organization",
        request=OrganizationMemberUpsertSerializer,
        responses={201: OrganizationMembershipSerializer},
    )
    def post(self, request, org_id: int):
        org = _get_org_and_authorize(request.user, org_id, allowed_roles=(ROLE_ADMIN,))
        serializer = OrganizationMemberUpsertSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        if data.get("user_id"):
            target_user = User.objects.filter(id=data["user_id"]).first()
            if target_user is None:
                raise NotFoundError("Target user not found.", code="USER_NOT_FOUND")
        else:
            target_user, _ = services._get_or_create_org_user(
                organization=org, email=data["email"].strip(),
                password=data.get("password", ""),
                first_name=data.get("first_name", ""),
                last_name=data.get("last_name", ""),
                is_staff=data["role_name"] in ORG_STAFF_ROLES,
            )

        membership, created = services.add_or_update_member(
            organization=org,
            user=target_user,
            role_name=data["role_name"],
            invited_by=request.user,
            is_active=data.get("is_active", True),
            is_default=data.get("is_default"),
        )
        log_admin_action(
            actor=request.user,
            organization=org,
            action="ORG_MEMBER_ADD" if created else "ORG_MEMBER_UPDATE",
            entity_type="OrganizationMembership",
            entity_id=str(membership.id),
            after_data={
                "user_id": target_user.id,
                "user_email": target_user.email,
                "role_name": membership.role.role_name,
                "is_active": membership.is_active,
            },
            ip_address=get_client_ip(request),
        )
        return success_response(
            data=OrganizationMembershipSerializer(membership).data,
            message="Organization member saved.",
            status_code=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class AdminOrganizationMemberDetailView(APIView):
    """Update or remove a specific user's membership in an organization."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Admin - Organizations"],
        summary="Update organization member role/status",
        request=OrganizationMemberUpdateSerializer,
        responses={200: OrganizationMembershipSerializer},
    )
    def patch(self, request, org_id: int, user_id: int):
        org = _get_org_and_authorize(request.user, org_id, allowed_roles=(ROLE_ADMIN,))
        membership = (
            OrganizationMembership.objects.select_related("user", "role", "organization")
            .filter(organization=org, user_id=user_id)
            .first()
        )
        if membership is None:
            raise NotFoundError(
                "Organization membership not found.", code="MEMBERSHIP_NOT_FOUND"
            )

        serializer = OrganizationMemberUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if not data:
            raise ValidationError("No fields provided to update.", code="EMPTY_UPDATE")

        before = {
            "role_name": membership.role.role_name,
            "is_active": membership.is_active,
        }
        updated_membership, _ = services.add_or_update_member(
            organization=org,
            user=membership.user,
            role_name=data.get("role_name", membership.role.role_name),
            invited_by=request.user,
            is_active=data.get("is_active", membership.is_active),
            is_default=data.get("is_default"),
        )
        log_admin_action(
            actor=request.user,
            organization=org,
            action="ORG_MEMBER_UPDATE",
            entity_type="OrganizationMembership",
            entity_id=str(updated_membership.id),
            before_data=before,
            after_data={
                "role_name": updated_membership.role.role_name,
                "is_active": updated_membership.is_active,
            },
            ip_address=get_client_ip(request),
        )
        return success_response(
            data=OrganizationMembershipSerializer(updated_membership).data,
            message="Organization member updated.",
        )

    @extend_schema(
        tags=["Admin - Organizations"],
        summary="Remove user from organization",
        responses={200: schema.success("MemberRemoval")},
    )
    def delete(self, request, org_id: int, user_id: int):
        org = _get_org_and_authorize(request.user, org_id, allowed_roles=(ROLE_ADMIN,))
        target_user = User.objects.filter(id=user_id).first()
        if target_user is None:
            raise NotFoundError("Target user not found.", code="USER_NOT_FOUND")

        services.remove_member(
            organization=org,
            user=target_user,
            allow_last_admin=is_platform_super_admin(request.user),
        )
        log_admin_action(
            actor=request.user,
            organization=org,
            action="ORG_MEMBER_REMOVE",
            entity_type="OrganizationMembership",
            entity_id=f"{org.id}:{target_user.id}",
            before_data={"user_id": target_user.id, "user_email": target_user.email},
            ip_address=get_client_ip(request),
        )
        return success_response(message="Member removed from organization.")


class PublicOrganizationListView(APIView):
    """List active, non-platform organizations for login and public Information Hub selection."""

    permission_classes = [AllowAny]

    @extend_schema(
        tags=["Organizations"],
        summary="List public active organizations",
        responses={200: PublicOrganizationSerializer(many=True)},
    )
    def get(self, request):
        qs = Organization.objects.filter(
            is_active=True,
            is_platform_org=False,
        ).order_by("name", "id")

        slug = request.query_params.get("slug")
        if slug is not None:
            qs = qs.filter(slug=slug.strip())

        search = request.query_params.get("search")
        if search and search.strip():
            term = search.strip()
            qs = qs.filter(
                Q(name__icontains=term)
                | Q(code__icontains=term)
                | Q(slug__icontains=term)
            )

        response = success_response(data=PublicOrganizationSerializer(qs, many=True).data)
        response["Cache-Control"] = "no-store"
        return response


class MyOrganizationsView(APIView):
    """List the authenticated user's active organization memberships."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Organizations"],
        summary="List my organizations and roles",
        responses={200: OrganizationMembershipSerializer(many=True)},
    )
    def get(self, request):
        memberships = (
            OrganizationMembership.objects.filter(
                user=request.user,
                is_active=True,
                organization__is_active=True,
            )
            .select_related("organization", "role", "user")
            .order_by("-is_default", "organization__name")
        )
        return success_response(
            data=OrganizationMembershipSerializer(memberships, many=True).data
        )


class SetDefaultOrganizationView(APIView):
    """Set the authenticated user's default organization."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Organizations"],
        summary="Set default active organization",
        responses={200: schema.success("SetDefaultOrganization", OrganizationMembershipSerializer())},
        request=None,
    )
    def post(self, request, org_id: int):
        org = Organization.objects.filter(id=org_id, is_active=True).first()
        if org is None:
            raise NotFoundError("Organization not found.", code="ORGANIZATION_NOT_FOUND")
        membership = services.set_default_organization(request.user, org)
        return success_response(
            data=OrganizationMembershipSerializer(membership).data,
            message=f"Default organization set to {org.name}.",
        )



MEMBER_IP = schema.success("MemberExecutionIp",
    status=serializers.CharField(),
    ip=serializers.CharField(allow_null=True))


class MemberExecutionIPView(APIView):
    permission_classes = [IsVerifiedUser]

    def _member(self, request, *, for_update=False):
        organization = resolve_auth_organization(request=request)
        if organization is None:
            return None
        memberships = OrganizationMembership.objects.filter(
            organization=organization, user=request.user, is_active=True,
        )
        if for_update:
            memberships = memberships.select_for_update()
        return memberships.first()

    @extend_schema(
        responses={200: MEMBER_IP},
    )
    def get(self, request):
        return success_response(data=static_ip_status(self._member(request)))

    @extend_schema(
        request=None,
        responses={200: MEMBER_IP},
    )
    @transaction.atomic
    def post(self, request):
        return success_response(data=static_ip_status(
            self._member(request, for_update=True), request_ip=True,
        ))
