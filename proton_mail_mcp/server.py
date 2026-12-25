"""FastMCP HTTP server with mandatory bearer authentication."""

from __future__ import annotations

import hmac

import uvicorn
from fastmcp import FastMCP
from starlette.datastructures import Headers
from starlette.middleware import Middleware
from starlette.responses import JSONResponse

from .config import Settings
from .tools import MailService, register_tools


class BearerAuthMiddleware:
    """Reject requests without the configured static bearer token."""

    def __init__(self, app, token: str):
        self.app = app
        self.token = token

    async def __call__(self, scope, receive, send) -> None:
        if scope['type'] != 'http':
            await self.app(scope, receive, send)
            return
        authorization = Headers(scope=scope).get('authorization', '')
        expected = f'Bearer {self.token}'
        if not hmac.compare_digest(authorization, expected):
            response = JSONResponse({'error': 'unauthorized'}, status_code=401)
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)


def create_mcp(settings: Settings, service: MailService | None = None) -> FastMCP:
    service = service or MailService(settings)
    mcp = FastMCP('proton-mail')
    register_tools(mcp, service, settings.mcp_read_only)
    return mcp


def create_app(settings: Settings, service: MailService | None = None):
    settings.validate()
    mcp = create_mcp(settings, service)
    return mcp.http_app(
        path='/mcp',
        middleware=[Middleware(BearerAuthMiddleware, token=settings.mcp_auth_token)],
    )


def main() -> None:
    settings = Settings.from_env()
    app = create_app(settings)
    uvicorn.run(app, host=settings.mcp_host, port=settings.mcp_port)


if __name__ == '__main__':
    main()
