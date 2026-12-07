"""Staging transport boundary, tested without importing BTA or any provider.

Attach to the actual candidate only after the deployment and live-test gates.
Vercel supplies the token server-side. It is never browser authentication.
"""
import hmac
import os
import json


class StageGateway:
    def __init__(self, application, token, enabled=False):
        if not token or len(token) < 32:
            raise ValueError("A staging-only server token is required")
        self.application = application
        self.authorization = ("Bearer " + token).encode("ascii")
        self.enabled = enabled

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            return await self.application(scope, receive, send)
        if scope["type"] != "http":
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1008})
            return
        path = scope.get("path", "")
        method = scope.get("method", "")
        if path == "/_stage/health" and method == "GET" and not scope.get("query_string"):
            return await self.respond(send, 200, {"status": "stage-armed" if self.enabled else "stage-disarmed"})
        authorization = [value for name, value in scope.get("headers", []) if name.lower() == b"authorization"]
        if len(authorization) != 1 or not hmac.compare_digest(authorization[0], self.authorization):
            return await self.respond(send, 401, {"status": "unauthorized"})
        allowed = {"/api/query": "POST", "/api/results": "POST", "/api/results/stream": "POST",
                   "/api/scripture/options": "GET", "/health": "GET"}
        from backend.account_local_runtime import STAGE_ACCOUNT_ROUTES, STAGE_WEB_ROUTES

        live = os.getenv("BTA_PUBLIC_WEB_ACCOUNTS") == "1"
        routes = STAGE_WEB_ROUTES if live else STAGE_ACCOUNT_ROUTES
        if live:
            allowed = {"/health": "GET"}
        account_route = path in routes
        if (path not in allowed and not account_route) or scope.get("query_string"):
            return await self.respond(send, 404, {"status": "not-found"})
        if method not in (routes[path] if account_route else {allowed[path]}):
            return await self.respond(send, 405, {"status": "method-not-allowed"})
        if not self.enabled:
            return await self.respond(send, 503, {"status": "stage-disarmed"})

        # Forward no browser cookies, authorization or forwarded-origin claims.
        protected_scope = dict(scope)
        protected_scope["headers"] = [
            (name, value) for name, value in scope.get("headers", [])
            if name.lower() == b"content-type" or (
                account_route and name.lower() in {
                    b"origin", b"x-bta-stage-account-gateway", b"x-bta-stage-account-session",
                }
            ) or (path == "/accounts/web/restore-session" and name.lower() == b"cookie")
        ]

        async def protected_send(message):
            if message["type"] == "http.response.start":
                message = dict(message)
                message["headers"] = [
                    (name, value) for name, value in message.get("headers", [])
                    if name.lower() == b"content-type" or (
                        path in {"/accounts/web/verify-code", "/accounts/web/restore-session", "/accounts/logout"}
                        and name.lower() == b"set-cookie"
                    )
                ] + [(b"cache-control", b"no-store"), (b"referrer-policy", b"no-referrer")]
            await send(message)

        return await self.application(protected_scope, receive, protected_send)

    @staticmethod
    async def respond(send, status, body):
        await send({"type": "http.response.start", "status": status, "headers": [
            (b"content-type", b"application/json"), (b"cache-control", b"no-store")
        ]})
        await send({"type": "http.response.body", "body": json.dumps(body).encode()})
