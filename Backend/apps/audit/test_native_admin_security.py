"""Synthetic checks for immutable audit administration and tenant visibility."""
from django.contrib import admin
from django.contrib.auth.models import Permission
from django.test import Client, RequestFactory, TestCase

from apps.accounts.models import Role, User
from apps.audit.models import AdminAuditLog, UserActivityLog
from apps.audit.services import log_admin_action, log_user_activity
from apps.organizations.models import Organization, OrganizationMembership
from apps.organizations.services import add_or_update_member


class NativeAuditAdminSecurityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.alpha = Organization.objects.create(name="Audit Alpha", code="AUD-A", slug="audit-alpha")
        cls.beta = Organization.objects.create(name="Audit Beta", code="AUD-B", slug="audit-beta")
        cls.support = User.objects.create_user(email="audit-support@example.test", is_verified=True)
        cls.analyst = User.objects.create_user(email="audit-analyst@example.test", is_verified=True)
        cls.org_admin = User.objects.create_user(email="audit-admin@example.test", is_verified=True)
        cls.platform = User.objects.create_user(email="audit-platform@example.test", is_verified=True, is_staff=True, is_superuser=True)
        for user, role in (
            (cls.support, Role.RoleName.SUPPORT),
            (cls.analyst, Role.RoleName.RESEARCH_ANALYST),
            (cls.org_admin, Role.RoleName.ORG_ADMIN),
        ):
            add_or_update_member(organization=cls.alpha, user=user, role_name=role)
        # Legacy cross-tenant account: global permission must not leak into a different role.
        add_or_update_member(organization=cls.beta, user=cls.support, role_name=Role.RoleName.RESEARCH_ANALYST)
        cls.own = log_admin_action(actor=cls.org_admin, organization=cls.alpha, action="OWN-SYNTHETIC-AUDIT", entity_type="Fixture", entity_id="own", after_data={"value": "private fixture"})
        cls.foreign = log_admin_action(actor=cls.analyst, organization=cls.beta, action="FOREIGN-SYNTHETIC-AUDIT", entity_type="Fixture", entity_id="foreign")
        cls.global_log = log_admin_action(actor=cls.platform, action="GLOBAL-SYNTHETIC-AUDIT", entity_type="Fixture", entity_id="global")
        cls.activity = log_user_activity(user=cls.org_admin, activity_type="synthetic", metadata={"value": "private activity fixture"})

    def request(self, user):
        request = RequestFactory().get("/django-admin/audit/")
        request.user = User.objects.get(pk=user.pk)
        return request

    def test_authorized_staff_only_view_own_permitted_tenant(self):
        model_admin = admin.site._registry[AdminAuditLog]
        for user in (self.support, self.org_admin):
            with self.subTest(user=user):
                request = self.request(user)
                self.assertTrue(model_admin.has_module_permission(request))
                self.assertTrue(model_admin.has_view_permission(request, self.own))
                self.assertFalse(model_admin.has_view_permission(request, self.foreign))
                self.assertFalse(model_admin.has_view_permission(request, self.global_log))
                self.assertEqual(set(model_admin.get_queryset(request)), {self.own})

    def test_analyst_is_denied_even_with_explicit_global_view_grant(self):
        self.analyst.user_permissions.add(Permission.objects.get(content_type__app_label="audit", codename="view_adminauditlog"))
        model_admin = admin.site._registry[AdminAuditLog]
        request = self.request(self.analyst)
        self.assertFalse(model_admin.has_module_permission(request))
        self.assertFalse(model_admin.has_view_permission(request, self.own))
        self.assertFalse(model_admin.get_queryset(request).exists())
        client = Client()
        client.force_login(self.analyst)
        self.assertEqual(client.get("/django-admin/audit/adminauditlog/").status_code, 403)

    def test_role_without_explicit_view_permission_is_denied(self):
        for group in self.org_admin.groups.all():
            group.permissions.remove(Permission.objects.get(content_type__app_label="audit", codename="view_adminauditlog"))
        model_admin = admin.site._registry[AdminAuditLog]
        request = self.request(self.org_admin)
        self.assertFalse(model_admin.has_view_permission(request))
        self.assertFalse(model_admin.get_queryset(request).exists())

    def test_revoked_and_inactive_memberships_do_not_authorize_view(self):
        model_admin = admin.site._registry[AdminAuditLog]
        OrganizationMembership.objects.filter(organization=self.alpha, user=self.support).update(is_active=False)
        self.assertFalse(model_admin.has_view_permission(self.request(self.support)))
        self.assertFalse(model_admin.get_queryset(self.request(self.support)).exists())
        self.alpha.is_active = False
        self.alpha.save(update_fields=["is_active"])
        self.assertFalse(model_admin.has_view_permission(self.request(self.org_admin)))

    def test_platform_can_view_all_audit_rows_but_no_one_can_write(self):
        model_admin = admin.site._registry[AdminAuditLog]
        platform_request = self.request(self.platform)
        self.assertEqual(set(model_admin.get_queryset(platform_request)), {self.own, self.foreign, self.global_log})
        for user in (self.platform, self.org_admin, self.support, self.analyst):
            request = self.request(user)
            with self.subTest(user=user):
                self.assertFalse(model_admin.has_add_permission(request))
                self.assertFalse(model_admin.has_change_permission(request, self.own))
                self.assertFalse(model_admin.has_delete_permission(request, self.own))
                self.assertEqual(model_admin.get_actions(request), {})

    def test_native_admin_list_and_detail_are_read_only_and_scoped(self):
        client = Client()
        client.force_login(self.support)
        prefix = "/django-admin/audit/adminauditlog/"
        response = client.get(prefix)
        self.assertContains(response, "OWN-SYNTHETIC-AUDIT")
        self.assertNotContains(response, "FOREIGN-SYNTHETIC-AUDIT")
        self.assertNotContains(response, "GLOBAL-SYNTHETIC-AUDIT")
        self.assertEqual(client.get(f"{prefix}{self.own.pk}/change/").status_code, 200)
        self.assertIn(client.get(f"{prefix}{self.foreign.pk}/change/").status_code, (302, 403, 404))
        self.assertEqual(client.post(prefix + "add/", {}).status_code, 403)
        self.assertEqual(client.post(f"{prefix}{self.own.pk}/change/", {"action": "tampered"}).status_code, 403)
        self.assertEqual(client.post(f"{prefix}{self.own.pk}/delete/", {"post": "yes"}).status_code, 403)
        self.own.refresh_from_db()
        self.assertEqual(self.own.action, "OWN-SYNTHETIC-AUDIT")

    def test_user_activity_has_no_tenant_provenance_and_is_platform_read_only(self):
        model_admin = admin.site._registry[UserActivityLog]
        self.support.user_permissions.add(Permission.objects.get(content_type__app_label="audit", codename="view_useractivitylog"))
        request = self.request(self.support)
        self.assertFalse(model_admin.has_module_permission(request))
        self.assertFalse(model_admin.has_view_permission(request, self.activity))
        self.assertFalse(model_admin.get_queryset(request).exists())
        request = self.request(self.platform)
        self.assertTrue(model_admin.has_view_permission(request, self.activity))
        self.assertEqual(list(model_admin.get_queryset(request)), [self.activity])
        self.assertFalse(model_admin.has_add_permission(request))
        self.assertFalse(model_admin.has_change_permission(request, self.activity))
        self.assertFalse(model_admin.has_delete_permission(request, self.activity))
        self.assertEqual(model_admin.get_actions(request), {})
        # The services still write audit and activity evidence normally.
        log = log_user_activity(user=self.platform, activity_type="writer-check")
        self.assertTrue(UserActivityLog.objects.filter(pk=log.pk).exists())
