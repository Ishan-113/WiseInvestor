"""Resolve native portal authentication without guessing between duplicate emails."""
from django.contrib.auth.backends import ModelBackend
from apps.accounts.identity import find_identity
from apps.accounts.models import User


class TenantIdentityBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, organization=None, **kwargs):
        email = User.objects.normalize_email(kwargs.get("email") or username)
        if not email or password is None:
            return None
        user = find_identity(organization=organization, email__iexact=email)
        if organization is not None and user is None:
            user = find_identity(email__iexact=email, account_organization_id__isnull=True, is_superuser=True)
        if organization is None and user is None:
            user = find_identity(email__iexact=email, account_organization_id__isnull=True, is_superuser=True)
        if user is None:
            User().set_password(password)
            return None
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
