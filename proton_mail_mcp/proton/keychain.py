"""Proton mailbox and address key-chain helpers."""

from __future__ import annotations

from . import srp
from .crypto import _decrypt_with_key


def derive_mailbox_password(mailbox_password: str, key_salt_b64: str) -> str:
    """Derive the mailbox passphrase from the user's key salt."""
    return srp.mailbox_password(mailbox_password.encode('utf-8'), key_salt_b64)


def unlock_address_passphrase(
    user_private_key_armored: str,
    address_key_token_armored: str,
    mailbox_pass: str,
) -> str:
    """Decrypt an address-key token with the primary user key."""
    return _decrypt_with_key(
        address_key_token_armored,
        user_private_key_armored,
        mailbox_pass,
    ).decode('utf-8')
