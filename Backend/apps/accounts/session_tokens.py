"""Absolute authenticated investor session lifetime, independent of JWT rotation."""
from django.contrib.auth import get_user_model
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken
from rest_framework_simplejwt.utils import datetime_to_epoch


SESSION_DEADLINE = "session_expires_at"
SESSION_SECONDS = 24 * 60 * 60


def _verify_deadline(token):
    # Old rotating refresh tokens have no trustworthy original login time.
    # Re-authenticate rather than silently granting them a fresh 24-hour window.
    deadline = token.payload.get(SESSION_DEADLINE)
    if type(deadline) is not int or deadline <= datetime_to_epoch(token.current_time):
        raise TokenError("Session expired. Sign in again.")


class SessionAccessToken(AccessToken):
    def verify(self):
        super().verify()
        _verify_deadline(self)


class SessionRefreshToken(RefreshToken):
    access_token_class = SessionAccessToken

    def __init__(self, token=None, verify=True):
        super().__init__(token, verify=verify)
        if token is None:
            self[SESSION_DEADLINE] = self["iat"] + SESSION_SECONDS
            self["exp"] = min(self["exp"], self[SESSION_DEADLINE])

    def verify(self):
        super().verify()
        _verify_deadline(self)

    def set_exp(self, claim="exp", from_time=None, lifetime=None):
        super().set_exp(claim, from_time, lifetime)
        if claim == "exp" and SESSION_DEADLINE in self.payload:
            self["exp"] = min(self["exp"], self[SESSION_DEADLINE])

    @property
    def access_token(self):
        access = super().access_token
        access["exp"] = min(access["exp"], self[SESSION_DEADLINE])
        return access


class AbsoluteSessionRefreshSerializer(TokenRefreshSerializer):
    token_class = SessionRefreshToken

    def validate(self, attrs):
        try:
            return super().validate(attrs)
        except get_user_model().DoesNotExist as exc:
            # A deleted account is an invalid session, not a server outage.
            raise TokenError("Session expired. Sign in again.") from exc
