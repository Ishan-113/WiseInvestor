"""Django Channels WebSocket consumer for real-time user order updates."""
from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication


@database_sync_to_async
def _authenticate_ws_token(token_str: str) -> int | None:
    if not token_str:
        return None
    try:
        authentication = JWTAuthentication()
        token = authentication.get_validated_token(token_str)
        return authentication.get_user(token).pk
    except AuthenticationFailed:
        return None


class OrderUpdatesConsumer(AsyncJsonWebsocketConsumer):
    """WebSocket stream pushing order & execution updates for the authenticated user."""

    async def connect(self):
        query = parse_qs(self.scope.get("query_string", b"").decode("utf-8"))
        token = (query.get("token") or [""])[0]
        user_id = await _authenticate_ws_token(token)
        if user_id is None:
            await self.close(code=4001)
            return

        self.group_name = f"user_orders_{user_id}"
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        if hasattr(self, "group_name"):
            await self.channel_layer.group_discard(self.group_name, self.channel_name)

    async def order_update(self, event):
        await self.send_json(event.get("payload", {}))
