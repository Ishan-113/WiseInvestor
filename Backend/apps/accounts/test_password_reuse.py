"""Platform-wide current-password reuse regressions, isolated fixtures only."""
import json
from unittest.mock import MagicMock, patch

from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.cache import cache
from django.core.exceptions import ValidationError as DjangoValidationError
from django.test import TestCase, SimpleTestCase, override_settings
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework.test import APIClient

from apps.accounts.constants import OTPPurpose
from apps.accounts.identity import otp_identity
from apps.accounts.models import Role, User
from apps.accounts.otp import create_otp, verify_otp
from apps.organizations.models import Organization
from apps.organizations.services import add_or_update_member
from common.exceptions import ValidationError
from common.utilities import hash_otp

OLD = "SecretTree!942"
NEW = "DifferentRiver!638"
MESSAGE = "New password must be different from your current password."


class PasswordReuseTests(TestCase):
    def setUp(self):
        cache.clear()
        self.a = Organization.objects.create(name="Alpha", slug="alpha", code="ALPHA")
        self.b = Organization.objects.create(name="Beta", slug="beta", code="BETA")
        self.user_a = User.objects.create_user("same@example.test", OLD, first_name="A",
            account_organization_id=self.a.pk, is_verified=True)
        self.user_b = User.objects.create_user("same@example.test", NEW, first_name="B",
            account_organization_id=self.b.pk, is_verified=True)
        self.api = APIClient()

    def _reset(self, user, org, code, new):
        return self.api.post(reverse("accounts:password-reset-confirm"),
            {"email":user.email,"otp":code,"new_password":new,"confirm_password":new},
            format="json", HTTP_X_ORGANIZATION_SLUG=org.slug)

    def test_same_password_rejected_without_hash_or_token_change_then_retry(self):
        for user, org, old, new in [(self.user_a,self.a,OLD,NEW),(self.user_b,self.b,NEW,OLD)]:
            with self.subTest(org=org.slug):
                stored=user.password
                code,_=create_otp(otp_identity(user), OTPPurpose.PASSWORD_RESET)
                wrong = "000000" if code != "000000" else "111111"
                denied=self._reset(user,org,wrong,old)
                self.assertEqual(denied.status_code,400)
                self.assertEqual(denied.data["error"]["code"],"INVALID_OTP")
                self.assertNotIn(MESSAGE,str(denied.data))
                same=self._reset(user,org,code,old)
                self.assertEqual(same.status_code,400,same.data)
                self.assertEqual(same.data["error"]["message"],MESSAGE)
                user.refresh_from_db()
                self.assertEqual(user.password,stored)
                success=self._reset(user,org,code,new)
                self.assertEqual(success.status_code,200,success.data)
                user.refresh_from_db()
                self.assertTrue(user.check_password(new))
                self.assertNotEqual(self._reset(user,org,code,old).status_code,200)

    def test_authenticated_change_rejects_current(self):
        self.api.force_authenticate(self.user_a)
        response=self.api.post(reverse("accounts:change-password"),
            {"current_password":OLD,"new_password":OLD,"confirm_password":OLD}, format="json")
        self.assertEqual(response.status_code,400,response.data)
        self.assertEqual(response.data["error"]["message"],MESSAGE)
        self.user_a.refresh_from_db()
        self.assertTrue(self.user_a.check_password(OLD))

    def test_organization_web_reset_rejects_current(self):
        add_or_update_member(organization=self.a,user=self.user_a,role_name=Role.RoleName.ORG_ADMIN)
        uid=urlsafe_base64_encode(force_bytes(self.user_a.pk))
        token=default_token_generator.make_token(self.user_a)
        url=reverse("org_portal:password_setup",kwargs={"organization_slug":self.a.slug,"uidb64":uid,"token":token})
        resp=self.client.post(url,{"new_password1":OLD,"new_password2":OLD})
        self.assertContains(resp,MESSAGE)
        self.user_a.refresh_from_db()
        self.assertTrue(self.user_a.check_password(OLD))
        resp=self.client.post(url,{"new_password1":NEW,"new_password2":NEW})
        self.assertEqual(resp.status_code,302)
        self.user_a.refresh_from_db()
        self.assertTrue(self.user_a.check_password(NEW))

    def test_superadmin_web_reset_rejects_current(self):
        user=User.objects.create_superuser("platform@example.test",OLD,first_name="Admin",is_verified=True)
        uid=urlsafe_base64_encode(force_bytes(user.pk))
        token=default_token_generator.make_token(user)
        url=reverse("superadmin:password_setup",kwargs={"uidb64":uid,"token":token})
        resp=self.client.post(url,{"new_password1":OLD,"new_password2":OLD})
        self.assertContains(resp,MESSAGE)
        user.refresh_from_db()
        self.assertTrue(user.check_password(OLD))
        resp=self.client.post(url,{"new_password1":NEW,"new_password2":NEW})
        self.assertEqual(resp.status_code,302)
        user.refresh_from_db()
        self.assertTrue(user.check_password(NEW))

    def test_shared_native_form_and_initial_password_setup(self):
        same=SetPasswordForm(self.user_a,{"new_password1":OLD,"new_password2":OLD})
        self.assertFalse(same.is_valid())
        self.assertIn(MESSAGE,str(same.errors))
        self.user_a.set_unusable_password()
        validate_password(NEW,user=self.user_a)
        pending=User.objects.create_user("pending@example.test",OLD,first_name="Pending",
            account_organization_id=self.a.pk,is_active=False,is_verified=False)
        validate_password(OLD,user=pending)


class VerifiedOTPCallbackTests(SimpleTestCase):
    @override_settings(OTP_USE_DJANGO_CACHE=False)
    def test_redis_rejected_policy_does_not_consume_successful_code(self):
        identity="fixture@example.test"; purpose=OTPPurpose.PASSWORD_RESET
        pipe=MagicMock(); pipe.__enter__.return_value=pipe
        pipe.get.return_value=json.dumps({"otp_hash":hash_otp("123456",purpose,identity),
            "attempts":0,"max_attempts":5,"binding":None})
        pipe.pttl.return_value=1000
        redis=MagicMock(); redis.pipeline.return_value=pipe
        callback=MagicMock(side_effect=DjangoValidationError(MESSAGE))
        with patch("apps.accounts.otp.get_otp_redis_client",return_value=redis):
            with self.assertRaises(DjangoValidationError):
                verify_otp(identity,purpose,"123456",before_consume=callback)
            callback.assert_called_once()
            pipe.delete.assert_not_called()
            pipe.execute.assert_not_called()
            callback.reset_mock(side_effect=True)
            self.assertTrue(verify_otp(identity,purpose,"123456",before_consume=callback))
            pipe.delete.assert_called_once()
            pipe.execute.assert_called_once()
