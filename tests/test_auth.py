"""Authentication and read-only behavior tests."""

import pytest
from fastmcp import FastMCP
from starlette.testclient import TestClient

from proton_mail_mcp.config import Settings
from proton_mail_mcp.server import BearerAuthMiddleware
from proton_mail_mcp.tools import (
    READ_TOOL_NAMES,
    WRITE_TOOL_NAMES,
    MailService,
    register_tools,
)


async def _app(scope, receive, send):
    from starlette.responses import JSONResponse

    response = JSONResponse({'ok': True})
    await response(scope, receive, send)


# REQ-022
def test_bearer_auth_allows_valid_token():
    client = TestClient(BearerAuthMiddleware(_app, '1234567890abcdef'))
    response = client.get('/', headers={'Authorization': 'Bearer 1234567890abcdef'})
    assert response.status_code == 200


@pytest.mark.parametrize('header', ['', 'Bearer wrong', 'wrong', 'Bearer'])
# REQ-022
def test_bearer_auth_rejects_invalid_token(header):
    client = TestClient(BearerAuthMiddleware(_app, '1234567890abcdef'))
    response = client.get('/', headers={'Authorization': header} if header else {})
    assert response.status_code == 401


# REQ-022
def test_settings_reject_short_token():
    settings = Settings(
        proton_username='user@example.com',
        proton_password='password',
        mailbox_password='mailbox',
        mcp_auth_token='short',
    )
    with pytest.raises(ValueError, match='MCP_AUTH_TOKEN'):
        settings.validate()


# REQ-020
def test_read_only_service_rejects_write():
    settings = Settings(
        proton_username='user@example.com',
        proton_password='password',
        mailbox_password='mailbox',
        mcp_auth_token='1234567890abcdef',
        mcp_read_only=True,
    )
    service = MailService(settings)
    with pytest.raises(PermissionError, match='read-only'):
        service.require_write()


@pytest.mark.asyncio
# REQ-020
async def test_read_only_registers_only_read_tools():
    settings = Settings(
        proton_username='user@example.com',
        proton_password='password',
        mailbox_password='mailbox',
        mcp_auth_token='1234567890abcdef',
        mcp_read_only=True,
    )
    service = MailService(settings)
    mcp = FastMCP('test')
    register_tools(mcp, service, read_only=True)
    tools = await mcp.list_tools()
    assert {tool.name for tool in tools} == READ_TOOL_NAMES
    assert not READ_TOOL_NAMES & WRITE_TOOL_NAMES
