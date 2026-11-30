"""ASGI configuration for WiseInvestor (HTTP + Django Channels WebSockets)."""
import os

from channels.routing import ProtocolTypeRouter, URLRouter
from channels.security.websocket import AllowedHostsOriginValidator
from django.conf import settings
from django.core.asgi import get_asgi_application
from django.urls import path

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

django_asgi_app = get_asgi_application()


def get_websocket_urlpatterns():
    """Collect WebSocket URL patterns lazily after Django setup."""
    from apps.orders.consumers import OrderUpdatesConsumer

    return [
        path("ws/orders/", OrderUpdatesConsumer.as_asgi()),
    ]


class MobileAndWebOriginValidator:
    """
    Validate Origin header for browser WebSockets while allowing native mobile
    clients (e.g., Flutter Android/iOS) that do not send an Origin header.
    All connections still require JWT authentication inside the consumer.
    """

    def __init__(self, app):
        self.app = app
        self.host_validator = AllowedHostsOriginValidator(app)

    async def __call__(self, scope, receive, send):
        headers = dict(scope.get("headers", []))
        if b"origin" not in headers:
            return await self.app(scope, receive, send)
        if settings.DEBUG and getattr(settings, "CORS_ALLOW_ALL_ORIGINS", False):
            return await self.app(scope, receive, send)
        return await self.host_validator(scope, receive, send)


application = ProtocolTypeRouter(
    {
        "http": django_asgi_app,
        "websocket": MobileAndWebOriginValidator(
            URLRouter(get_websocket_urlpatterns())
        ),
    }
)
