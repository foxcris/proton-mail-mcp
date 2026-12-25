"""Environment-based configuration without secret representations."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


@dataclass
class Settings:
    proton_username: str
    proton_password: str = field(repr=False)
    totp_seed: str = field(repr=False, default='')
    mailbox_password: str = field(repr=False, default='')
    proton_address_email: str = ''
    mcp_auth_token: str = field(repr=False, default='')
    mcp_read_only: bool = False
    mcp_host: str = '127.0.0.1'
    mcp_port: int = 8099

    @classmethod
    def from_env(cls) -> 'Settings':
        settings = cls(
            proton_username=os.environ.get('PROTON_USERNAME', ''),
            proton_password=os.environ.get('PROTON_PASSWORD', ''),
            totp_seed=os.environ.get('TOTP_SEED', ''),
            mailbox_password=os.environ.get('MAILBOX_PASSWORD', '') or os.environ.get('PROTON_PASSWORD', ''),
            proton_address_email=os.environ.get('PROTON_ADDRESS_EMAIL', ''),
            mcp_auth_token=os.environ.get('MCP_AUTH_TOKEN', ''),
            mcp_read_only=os.environ.get('MCP_READ_ONLY', 'false').lower() in {'1', 'true', 'yes', 'on'},
            mcp_host=os.environ.get('MCP_HOST', '127.0.0.1'),
            mcp_port=int(os.environ.get('MCP_PORT', '8099')),
        )
        settings.validate()
        return settings

    def validate(self) -> None:
        if not self.proton_username:
            raise ValueError('PROTON_USERNAME is required')
        if not self.proton_password:
            raise ValueError('PROTON_PASSWORD is required')
        if not self.mailbox_password:
            raise ValueError('MAILBOX_PASSWORD is required')
        if len(self.mcp_auth_token) < 16:
            raise ValueError('MCP_AUTH_TOKEN must contain at least 16 characters')
        if not 1 <= self.mcp_port <= 65535:
            raise ValueError('MCP_PORT must be between 1 and 65535')
