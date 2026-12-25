"""Django Channels WebSocket consumer for authorized user order updates."""
from types import SimpleNamespace
from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError

from apps.organizations.context import resolve_organization_scope
from common.exceptions import WiseInvestorError
from common.permissions import is_platform_super_admin


@database_sync_to_async
def _authorize_ws_token(token_str, organization_id=None, *, expected_scope=None, execution_id=None):
    """Match HTTP session, active/verified identity and execution scoping rules.

    Re-resolve on event delivery, so a token or membership revoked after the
    connection opened cannot expose further order updates. Only the caller's
    own execution, scoped like the normal detail endpoint, may be delivered.
    """
    if not token_str:
        return None
    try:
        authentication = JWTAuthentication()
        token = authentication.get_validated_token(token_str)
        user = authentication.get_user(token)
        if not user.is_active or not user.is_verified:
            return None
        request = SimpleNamespace(
            user=user,
            headers={"X-Organization-ID": organization_id} if organization_id is not None else {},
            query_params={},
        )
        org, include_unscoped = resolve_organization_scope(request)
        org_id = org.pk if org is not None else None
        if user.account_organization_id is not None and user.account_organization_id != org_id:
            return None
        scope = (user.pk, org_id, include_unscoped, is_platform_super_admin(user))
        if expected_scope is not None and scope != expected_scope:
            return None
        visible = True
        if execution_id is not None:
            # Reuse the HTTP execution detail filter, including legacy scope
            # rules, rather than establishing a competing authorization path.
            from apps.executions.views import _scoped_executions_qs

            visible = _scoped_executions_qs(request).filter(pk=execution_id).exists()
        return scope, visible
    except (AuthenticationFailed, InvalidToken, TokenError, WiseInvestorError, TypeError, ValueError):
        return None


class OrderUpdatesConsumer(AsyncJsonWebsocketConsumer):
    """WebSocket updates for a verified user's current authorized tenant scope."""

    async def connect(self):
        try:
            query = parse_qs(self.scope.get("query_string", b"").decode("utf-8"), keep_blank_values=True)
            tokens = query.get("token", [])
            orgs = query.get("organization_id", [])
            header_orgs = [value.decode("utf-8") for name, value in self.scope.get("headers", []) if name.lower() == b"x-organization-id"]
            if len(tokens) != 1 or len(orgs) > 1 or len(header_orgs) > 1:
                await self.close(code=4001)
                return
            if orgs and header_orgs and orgs[0] != header_orgs[0]:
                await self.close(code=4001)
                return
            self._token = tokens[0]
            self._organization_id = (header_orgs or orgs or [None])[0]
        except (UnicodeDecodeError, TypeError, ValueError):
            await self.close(code=4001)
            return
        auth = await _authorize_ws_token(self._token, self._organization_id)
        if auth is None:
            await self.close(code=4001)
            return
        self._authorization_scope, _ = auth
        self.group_name = f"user_orders_{self._authorization_scope[0]}"
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        if hasattr(self, "group_name"):
            await self.channel_layer.group_discard(self.group_name, self.channel_name)
        self._token = None

    async def order_update(self, event):
        if not getattr(self, "_authorization_scope", None):
            return
        payload = event.get("payload", {})
        if not isinstance(payload, dict):
            return
        execution_id = payload.get("execution_id")
        if type(execution_id) is not int or execution_id <= 0:
            return
        auth = await _authorize_ws_token(self._token, self._organization_id,
                                         expected_scope=self._authorization_scope,
                                         execution_id=execution_id)
        if auth is None:
            self._authorization_scope = None
            self._token = None
            await self.close(code=4001)
            return
        _, visible = auth
        if visible:
            await self.send_json(payload)
