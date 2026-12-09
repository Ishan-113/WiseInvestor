"""Security and UX tests for OrganizationMembership Django Admin."""
from django.contrib.admin.sites import AdminSite
from django.test import Client, RequestFactory, TestCase
from django.urls import reverse

from apps.accounts.models import Role, User
from apps.accounts.services import ensure_default_role
from apps.organizations.admin import (
    OrganizationMembershipAdmin,
    OrganizationMembershipInline,
)
from apps.organizations.models import Organization, OrganizationMembership
from apps.organizations.services import add_or_update_member


class OrganizationMembershipAdminTests(TestCase):
    password = "StrongPass!123"

    @classmethod
    def setUpTestData(cls):
        cls.super_admin = User.objects.create_superuser(
            email="membership.super@wiseinvestor.test",
            password=cls.password,
            first_name="Membership",
            last_name="Super",
        )
        cls.org_alpha = Organization.objects.create(
            name="Alpha Membership Org",
            slug="alpha-membership-org",
            code="ALPHAMEM",
        )
        cls.org_beta = Organization.objects.create(
            name="Beta Membership Org",
            slug="beta-membership-org",
            code="BETAMEM",
        )
        cls.role_org_admin = ensure_default_role(Role.RoleName.ORG_ADMIN)
        cls.role_org_member = ensure_default_role(Role.RoleName.ORG_MEMBER)
        cls.role_analyst = ensure_default_role(Role.RoleName.RESEARCH_ANALYST)
        cls.role_support = ensure_default_role(Role.RoleName.SUPPORT)
        cls.role_user = ensure_default_role(Role.RoleName.USER)
        cls.role_super_admin = ensure_default_role(Role.RoleName.SUPER_ADMIN)
        cls.role_admin = ensure_default_role(Role.RoleName.ADMIN)

        cls.alpha_admin = User.objects.create_user(
            email="alpha.admin@membership.test",
            password=cls.password,
            first_name="Alpha",
            last_name="Admin",
            is_verified=True,
        )
        add_or_update_member(
            organization=cls.org_alpha,
            user=cls.alpha_admin,
            role_name=Role.RoleName.ORG_ADMIN,
        )
        cls.beta_admin = User.objects.create_user(
            email="beta.admin@membership.test",
            password=cls.password,
            first_name="Beta",
            last_name="Admin",
            is_verified=True,
        )
        add_or_update_member(
            organization=cls.org_beta,
            user=cls.beta_admin,
            role_name=Role.RoleName.ORG_ADMIN,
        )
        cls.alpha_member = User.objects.create_user(
            email="alpha.member@membership.test",
            password=cls.password,
            first_name="Alpha",
            last_name="Member",
            is_verified=True,
        )
        add_or_update_member(
            organization=cls.org_alpha,
            user=cls.alpha_member,
            role_name=Role.RoleName.ORG_MEMBER,
        )
        cls.beta_member = User.objects.create_user(
            email="beta.member@membership.test",
            password=cls.password,
            first_name="Beta",
            last_name="Member",
            is_verified=True,
        )
        add_or_update_member(
            organization=cls.org_beta,
            user=cls.beta_member,
            role_name=Role.RoleName.ORG_MEMBER,
        )
        cls.alpha_analyst = User.objects.create_user(
            email="alpha.analyst@membership.test",
            password=cls.password,
            first_name="Alpha",
            last_name="Analyst",
            is_verified=True,
        )
        add_or_update_member(
            organization=cls.org_alpha,
            user=cls.alpha_analyst,
            role_name=Role.RoleName.RESEARCH_ANALYST,
        )
        cls.outsider = User.objects.create_user(
            email="outsider@membership.test",
            password=cls.password,
            first_name="Out",
            last_name="Sider",
            is_verified=True,
            is_staff=True,
        )

        cls.alpha_membership = OrganizationMembership.objects.get(
            organization=cls.org_alpha, user=cls.alpha_member
        )
        cls.beta_membership = OrganizationMembership.objects.get(
            organization=cls.org_beta, user=cls.beta_member
        )
        cls.alpha_admin_membership = OrganizationMembership.objects.get(
            organization=cls.org_alpha, user=cls.alpha_admin
        )

    def _login(self, user):
        client = Client()
        client.force_login(user)
        return client

    def _changelist_url(self):
        return reverse("admin:organizations_organizationmembership_changelist")

    def _add_url(self):
        return reverse("admin:organizations_organizationmembership_add")

    def _change_url(self, membership):
        return reverse(
            "admin:organizations_organizationmembership_change",
            args=[membership.pk],
        )

    def _membership_payload(self, organization, user, role, is_active=True):
        payload = {
            "organization": organization.pk,
            "user": user.pk,
            "role": role.pk,
            "is_default": "",
            "invited_by": "",
        }
        if is_active:
            payload["is_active"] = "on"
        return payload

    def test_super_admin_can_list_create_edit_and_deactivate_across_orgs(self):
        client = self._login(self.super_admin)
        response = client.get(self._changelist_url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.alpha_member.email)
        self.assertContains(response, self.beta_member.email)
        self.assertContains(response, self.org_alpha.name)
        self.assertContains(response, self.org_beta.name)

        # Platform-wide search and organization filter work across tenants.
        response = client.get(
            self._changelist_url(), {"q": self.alpha_member.email}
        )
        self.assertContains(response, self.alpha_member.email)
        self.assertNotContains(response, self.beta_member.email)

        response = client.get(
            self._changelist_url(), {"organization": str(self.org_alpha.pk)}
        )
        self.assertContains(response, self.alpha_member.email)
        self.assertNotContains(response, self.beta_member.email)

        response = client.get(
            self._changelist_url(), {"role": str(self.role_org_member.pk)}
        )
        self.assertContains(response, self.alpha_member.email)
        self.assertNotContains(response, self.alpha_admin.email)

        new_user = User.objects.create_user(
            email="new.member@membership.test",
            password=self.password,
            first_name="New",
            last_name="Member",
            is_verified=True,
        )
        response = client.post(
            self._add_url(),
            self._membership_payload(
                self.org_beta, new_user, self.role_org_member
            ),
        )
        self.assertEqual(response.status_code, 302)
        membership = OrganizationMembership.objects.get(
            organization=self.org_beta, user=new_user
        )
        self.assertEqual(membership.role, self.role_org_member)
        self.assertTrue(membership.is_active)

        response = client.post(
            self._change_url(membership),
            self._membership_payload(
                self.org_beta, new_user, self.role_org_member, is_active=False
            ),
        )
        self.assertEqual(response.status_code, 302)
        membership.refresh_from_db()
        self.assertFalse(membership.is_active)

    def test_org_admin_only_sees_and_manages_own_organization(self):
        client = self._login(self.alpha_admin)
        response = client.get(self._changelist_url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.alpha_member.email)
        self.assertContains(response, self.alpha_admin.email)
        self.assertNotContains(response, self.beta_member.email)
        self.assertNotContains(response, self.beta_admin.email)
        self.assertNotContains(response, "SUPER_ADMIN")
        self.assertNotContains(response, ">ADMIN<")

        # Direct change URL for another organization's membership is not accessible.
        response = client.get(self._change_url(self.beta_membership))
        self.assertIn(response.status_code, (302, 404))

        # Crafted POST against the other organization's membership is rejected.
        response = client.post(
            self._change_url(self.beta_membership),
            self._membership_payload(
                self.org_beta,
                self.beta_member,
                self.role_org_member,
                is_active=False,
            ),
        )
        self.assertIn(response.status_code, (302, 404))
        self.beta_membership.refresh_from_db()
        self.assertTrue(self.beta_membership.is_active)

        # The tenant admin can deactivate a member in their own organization.
        response = client.post(
            self._change_url(self.alpha_membership),
            self._membership_payload(
                self.org_alpha,
                self.alpha_member,
                self.role_org_member,
                is_active=False,
            ),
        )
        self.assertEqual(response.status_code, 302)
        self.alpha_membership.refresh_from_db()
        self.assertFalse(self.alpha_membership.is_active)

        # The tenant admin can reactivate and assign an allowed tenant role.
        response = client.post(
            self._change_url(self.alpha_membership),
            self._membership_payload(
                self.org_alpha,
                self.alpha_member,
                self.role_analyst,
                is_active=True,
            ),
        )
        self.assertEqual(response.status_code, 302)
        self.alpha_membership.refresh_from_db()
        self.assertTrue(self.alpha_membership.is_active)
        self.assertEqual(self.alpha_membership.role, self.role_analyst)

    def test_org_admin_can_create_only_in_own_organization(self):
        client = self._login(self.alpha_admin)
        invitee = User.objects.create_user(
            email="invitee@membership.test",
            password=self.password,
            first_name="Invitee",
            last_name="Member",
            is_verified=True,
        )

        # The organization field is fixed to the admin's own organization.
        response = client.post(
            self._add_url(),
            {
                "user": invitee.pk,
                "role": self.role_org_member.pk,
                "is_active": "on",
                "is_default": "",
                "invited_by": "",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            OrganizationMembership.objects.filter(
                organization=self.org_alpha,
                user=invitee,
                role=self.role_org_member,
            ).exists()
        )

        # A crafted POST naming another organization must not create there.
        other_invitee = User.objects.create_user(
            email="other.invitee@membership.test",
            password=self.password,
            first_name="Other",
            last_name="Invitee",
            is_verified=True,
        )
        client.post(
            self._add_url(),
            self._membership_payload(
                self.org_beta, other_invitee, self.role_org_member
            ),
        )
        self.assertFalse(
            OrganizationMembership.objects.filter(
                organization=self.org_beta, user=other_invitee
            ).exists()
        )

    def test_org_admin_cannot_change_membership_organization(self):
        multi_admin = User.objects.create_user(
            email="multi.admin@membership.test",
            password=self.password,
            first_name="Multi",
            last_name="Admin",
            is_verified=True,
        )
        add_or_update_member(
            organization=self.org_alpha,
            user=multi_admin,
            role_name=Role.RoleName.ORG_ADMIN,
        )
        add_or_update_member(
            organization=self.org_beta,
            user=multi_admin,
            role_name=Role.RoleName.ORG_ADMIN,
        )
        membership = OrganizationMembership.objects.get(
            organization=self.org_alpha, user=multi_admin
        )

        client = self._login(multi_admin)
        response = client.post(
            self._change_url(membership),
            self._membership_payload(
                self.org_beta, multi_admin, self.role_org_admin
            ),
        )
        self.assertEqual(response.status_code, 302)
        membership.refresh_from_db()
        self.assertEqual(membership.organization, self.org_alpha)

    def test_org_admin_cannot_assign_platform_or_other_roles(self):
        client = self._login(self.alpha_admin)

        for role in (self.role_super_admin, self.role_admin):
            with self.subTest(role=role.role_name):
                response = client.post(
                    self._change_url(self.alpha_membership),
                    self._membership_payload(
                        self.org_alpha, self.alpha_member, role
                    ),
                )
                self.assertEqual(response.status_code, 200)
                self.alpha_membership.refresh_from_db()
                self.assertEqual(self.alpha_membership.role, self.role_org_member)

                new_user = User.objects.create_user(
                    email=f"blocked.{role.role_name.lower()}@membership.test",
                    password=self.password,
                    first_name="Blocked",
                    last_name="Member",
                    is_verified=True,
                )
                response = client.post(
                    self._add_url(),
                    self._membership_payload(self.org_alpha, new_user, role),
                )
                self.assertEqual(response.status_code, 200)
                self.assertFalse(
                    OrganizationMembership.objects.filter(
                        organization=self.org_alpha, user=new_user
                    ).exists()
                )

        # Tenant role choices exclude the platform-level roles.
        request = RequestFactory().get("/django-admin/")
        request.user = self.alpha_admin
        membership_admin = OrganizationMembershipAdmin(
            OrganizationMembership, AdminSite()
        )
        self.assertNotIn(
            "organization", membership_admin.get_autocomplete_fields(request)
        )
        role_field = membership_admin.formfield_for_foreignkey(
            OrganizationMembership._meta.get_field("role"), request
        )
        role_names = set(role_field.queryset.values_list("role_name", flat=True))
        self.assertNotIn(Role.RoleName.SUPER_ADMIN, role_names)
        self.assertNotIn(Role.RoleName.ADMIN, role_names)
        self.assertIn(Role.RoleName.ORG_ADMIN, role_names)

        inline = OrganizationMembershipInline(Organization, AdminSite())
        inline_role_field = inline.formfield_for_foreignkey(
            OrganizationMembership._meta.get_field("role"), request
        )
        inline_role_names = set(
            inline_role_field.queryset.values_list("role_name", flat=True)
        )
        self.assertNotIn(Role.RoleName.SUPER_ADMIN, inline_role_names)
        self.assertNotIn(Role.RoleName.ADMIN, inline_role_names)
        self.assertFalse(
            inline.has_delete_permission(request, self.org_alpha)
        )

        super_request = RequestFactory().get("/django-admin/")
        super_request.user = self.super_admin
        self.assertTrue(
            inline.has_delete_permission(super_request, self.org_alpha)
        )

    def test_duplicate_membership_is_rejected(self):
        client = self._login(self.super_admin)
        response = client.post(
            self._add_url(),
            self._membership_payload(
                self.org_alpha, self.alpha_member, self.role_org_member
            ),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response, "already a member of the selected organization"
        )
        self.assertEqual(
            OrganizationMembership.objects.filter(
                organization=self.org_alpha, user=self.alpha_member
            ).count(),
            1,
        )

    def test_last_active_org_admin_cannot_be_deactivated(self):
        client = self._login(self.alpha_admin)
        response = client.post(
            self._change_url(self.alpha_admin_membership),
            self._membership_payload(
                self.org_alpha,
                self.alpha_admin,
                self.role_org_admin,
                is_active=False,
            ),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "last active organization admin")
        self.alpha_admin_membership.refresh_from_db()
        self.assertTrue(self.alpha_admin_membership.is_active)

    def test_unauthorized_staff_cannot_access_membership_admin(self):
        for user in (self.outsider, self.alpha_analyst):
            with self.subTest(user=user.email):
                client = self._login(user)
                response = client.get(self._changelist_url())
                self.assertEqual(response.status_code, 403)
                response = client.get(self._add_url())
                self.assertEqual(response.status_code, 403)

    def test_org_admin_cannot_delete_memberships(self):
        client = self._login(self.alpha_admin)
        response = client.get(
            reverse(
                "admin:organizations_organizationmembership_delete",
                args=[self.alpha_membership.pk],
            )
        )
        self.assertEqual(response.status_code, 403)
        response = client.post(
            reverse(
                "admin:organizations_organizationmembership_delete",
                args=[self.alpha_membership.pk],
            ),
            {"post": "yes"},
        )
        self.assertEqual(response.status_code, 403)
        self.assertTrue(
            OrganizationMembership.objects.filter(
                pk=self.alpha_membership.pk
            ).exists()
        )

    def test_org_admin_cannot_see_or_edit_platform_role_memberships(self):
        platform_user = User.objects.create_user(
            email="platform.admin@membership.test",
            password=self.password,
            first_name="Platform",
            last_name="Admin",
            is_verified=True,
        )
        platform_membership = OrganizationMembership.objects.create(
            organization=self.org_alpha,
            user=platform_user,
            role=self.role_admin,
            is_active=True,
        )

        client = self._login(self.alpha_admin)
        response = client.get(self._changelist_url())
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, platform_user.email)
        self.assertNotContains(response, self.org_beta.name)

        response = client.get(self._change_url(platform_membership))
        self.assertIn(response.status_code, (302, 403))

        response = client.post(
            self._change_url(platform_membership),
            self._membership_payload(
                self.org_alpha, platform_user, self.role_org_member
            ),
        )
        self.assertIn(response.status_code, (302, 403))
        platform_membership.refresh_from_db()
        self.assertEqual(platform_membership.role, self.role_admin)
        self.assertTrue(platform_membership.is_active)

    def _organization_payload(self, org, membership, role, is_active=True):
        payload = {
            "name": org.name,
            "code": org.code,
            "slug": org.slug,
            "contact_email": org.contact_email,
            "description": org.description,
            "settings": "{}",
            "created_by": "",
            "admin_email": "",
            "admin_first_name": "",
            "admin_last_name": "",
            "admin_password": "",
            "memberships-TOTAL_FORMS": "1",
            "memberships-INITIAL_FORMS": "1",
            "memberships-MIN_NUM_FORMS": "0",
            "memberships-MAX_NUM_FORMS": "1000",
            "memberships-0-id": str(membership.pk),
            "memberships-0-user": str(membership.user_id),
            "memberships-0-role": str(role.pk),
            "memberships-0-is_default": "",
            "memberships-0-invited_by": "",
        }
        if is_active:
            payload["memberships-0-is_active"] = "on"
        if org.is_active:
            payload["is_active"] = "on"
        if org.is_platform_org:
            payload["is_platform_org"] = "on"
        return payload

    def test_org_admin_cannot_modify_platform_membership_via_organization_inline(
        self,
    ):
        platform_user = User.objects.create_user(
            email="inline.platform@membership.test",
            password=self.password,
            first_name="Inline",
            last_name="Platform",
            is_verified=True,
        )
        platform_membership = OrganizationMembership.objects.create(
            organization=self.org_alpha,
            user=platform_user,
            role=self.role_admin,
            is_active=True,
        )

        client = self._login(self.alpha_admin)
        url = reverse(
            "admin:organizations_organization_change", args=[self.org_alpha.pk]
        )
        response = client.post(
            url,
            self._organization_payload(
                self.org_alpha, platform_membership, self.role_org_member
            ),
        )
        self.assertEqual(response.status_code, 403)
        platform_membership.refresh_from_db()
        self.assertEqual(platform_membership.role, self.role_admin)
        self.assertTrue(platform_membership.is_active)

    def test_org_admin_cannot_escalate_role_via_organization_inline(self):
        client = self._login(self.alpha_admin)
        invitee = User.objects.create_user(
            email="inline.invitee@membership.test",
            password=self.password,
            first_name="Inline",
            last_name="Invitee",
            is_verified=True,
        )
        url = reverse(
            "admin:organizations_organization_change", args=[self.org_alpha.pk]
        )
        payload = {
            "name": self.org_alpha.name,
            "code": self.org_alpha.code,
            "slug": self.org_alpha.slug,
            "contact_email": self.org_alpha.contact_email,
            "description": self.org_alpha.description,
            "settings": "{}",
            "created_by": "",
            "admin_email": "",
            "admin_first_name": "",
            "admin_last_name": "",
            "admin_password": "",
            "is_active": "on",
            "memberships-TOTAL_FORMS": "1",
            "memberships-INITIAL_FORMS": "0",
            "memberships-MIN_NUM_FORMS": "0",
            "memberships-MAX_NUM_FORMS": "1000",
            "memberships-0-id": "",
            "memberships-0-user": str(invitee.pk),
            "memberships-0-role": str(self.role_super_admin.pk),
            "memberships-0-is_active": "on",
            "memberships-0-is_default": "",
            "memberships-0-invited_by": "",
        }
        response = client.post(url, payload)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            OrganizationMembership.objects.filter(
                organization=self.org_alpha, user=invitee
            ).exists()
        )

    def test_duplicate_membership_is_rejected_via_organization_inline(self):
        client = self._login(self.alpha_admin)
        url = reverse(
            "admin:organizations_organization_change", args=[self.org_alpha.pk]
        )
        payload = {
            "name": self.org_alpha.name,
            "code": self.org_alpha.code,
            "slug": self.org_alpha.slug,
            "contact_email": self.org_alpha.contact_email,
            "description": self.org_alpha.description,
            "settings": "{}",
            "created_by": "",
            "admin_email": "",
            "admin_first_name": "",
            "admin_last_name": "",
            "admin_password": "",
            "is_active": "on",
            "memberships-TOTAL_FORMS": "1",
            "memberships-INITIAL_FORMS": "0",
            "memberships-MIN_NUM_FORMS": "0",
            "memberships-MAX_NUM_FORMS": "1000",
            "memberships-0-id": "",
            "memberships-0-user": str(self.alpha_member.id),
            "memberships-0-role": str(self.role_org_member.pk),
            "memberships-0-is_active": "on",
            "memberships-0-is_default": "",
            "memberships-0-invited_by": "",
        }
        response = client.post(url, payload)
        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response, "already a member of the selected organization"
        )
        self.assertEqual(
            OrganizationMembership.objects.filter(
                organization=self.org_alpha, user=self.alpha_member
            ).count(),
            1,
        )

    def test_org_admin_cannot_demote_last_admin_via_organization_inline(self):
        client = self._login(self.alpha_admin)
        url = reverse(
            "admin:organizations_organization_change", args=[self.org_alpha.pk]
        )
        response = client.post(
            url,
            self._organization_payload(
                self.org_alpha,
                self.alpha_admin_membership,
                self.role_org_member,
            ),
        )
        self.assertEqual(response.status_code, 403)
        self.alpha_admin_membership.refresh_from_db()
        self.assertEqual(self.alpha_admin_membership.role, self.role_org_admin)
        self.assertTrue(self.alpha_admin_membership.is_active)

    def test_org_admin_cannot_bulk_delete_memberships(self):
        client = self._login(self.alpha_admin)
        response = client.get(self._changelist_url())
        self.assertNotContains(response, "delete_selected")

        response = client.post(
            self._changelist_url(),
            {
                "action": "delete_selected",
                "_selected_action": [str(self.alpha_membership.pk)],
                "post": "yes",
            },
        )
        self.assertIn(response.status_code, (200, 302, 403))
        self.assertTrue(
            OrganizationMembership.objects.filter(
                pk=self.alpha_membership.pk
            ).exists()
        )

    def test_super_admin_can_use_membership_inline_on_user_admin(self):
        client = self._login(self.super_admin)
        response = client.get(
            reverse("admin:accounts_user_change", args=[self.alpha_member.id])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "organization_memberships-TOTAL_FORMS")

    def test_org_admin_cannot_edit_memberships_via_user_admin_inline(self):
        client = self._login(self.alpha_admin)
        response = client.get(
            reverse("admin:accounts_user_change", args=[self.beta_member.id])
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "organization_memberships-TOTAL_FORMS")
        self.assertNotContains(response, "user_roles-TOTAL_FORMS")
