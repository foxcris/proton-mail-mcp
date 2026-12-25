"""Shared data models and safe API errors."""

from __future__ import annotations

from dataclasses import dataclass, field


class ProtonApiException(Exception):
    """An API error without response bodies or credentials."""

    def __init__(self, operation: str, http_code: int = -1, api_code: int = -1):
        self.operation = operation
        self.http_code = http_code
        self.api_code = api_code
        super().__init__(f'{operation} failed (HTTP {http_code}, API {api_code})')


@dataclass
class UnlockedAddress:
    """An address key unlocked for mail decryption and signing."""

    id: str
    email: str
    private_key: str
    passphrase: str = field(repr=False)
    public_key: str = field(repr=False)


@dataclass
class RecipientPreference:
    """Recipient key material and cleartext policy."""

    email: str
    public_keys: list[str] = field(default_factory=list, repr=False)
    allow_cleartext: bool = False
