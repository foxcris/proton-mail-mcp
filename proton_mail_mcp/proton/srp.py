"""Proton SRP authentication helpers.

The wire format uses little-endian fixed-width integers. The implementation
matches the official Proton Mail SRP flow and includes bcrypt-specific base64.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
from dataclasses import dataclass

import bcrypt


def expand_hash(data: bytes) -> bytes:
    """Return SHA-512(data||0) through SHA-512(data||3)."""
    out = b''
    for i in range(4):
        out += hashlib.sha512(data + bytes([i])).digest()
    return out


def to_wire_le(n: int, bit_length: int = 2048) -> bytes:
    """Convert an integer to a fixed-width little-endian wire value."""
    size = bit_length // 8
    be = n.to_bytes((n.bit_length() + 7) // 8 or 1, 'big')
    be = be[-size:] if len(be) > size else be
    out = bytearray(size)
    out[: len(be)] = be[::-1]
    return bytes(out)


def from_wire_le(wire: bytes) -> int:
    """Convert a little-endian wire value to an integer."""
    return int.from_bytes(wire[::-1], 'big')


_BCRYPT_ALPHABET = './ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789'


def bcrypt_base64_encode(data: bytes) -> str:
    """Encode bytes with bcrypt's alphabet and without padding."""
    out = []
    for i in range(0, len(data) - 2, 3):
        value = (data[i] << 16) | (data[i + 1] << 8) | data[i + 2]
        out.append(_BCRYPT_ALPHABET[(value >> 18) & 63])
        out.append(_BCRYPT_ALPHABET[(value >> 12) & 63])
        out.append(_BCRYPT_ALPHABET[(value >> 6) & 63])
        out.append(_BCRYPT_ALPHABET[value & 63])
    remainder = len(data) % 3
    if remainder == 1:
        value = data[-1] << 16
        out += [_BCRYPT_ALPHABET[(value >> 18) & 63], _BCRYPT_ALPHABET[(value >> 12) & 63]]
    elif remainder == 2:
        value = (data[-2] << 16) | (data[-1] << 8)
        out += [
            _BCRYPT_ALPHABET[(value >> 18) & 63],
            _BCRYPT_ALPHABET[(value >> 12) & 63],
            _BCRYPT_ALPHABET[(value >> 6) & 63],
        ]
    return ''.join(out)


def normalize_password(password: bytes) -> bytes:
    """Pre-hash passwords longer than bcrypt's 72-byte limit."""
    return hashlib.sha512(password).digest() if len(password) > 72 else password


def _bcrypt_mcf(password: bytes, salt: bytes) -> str:
    encoded_salt = bcrypt_base64_encode(salt)[:22]
    crypted = bcrypt.hashpw(
        normalize_password(password), b'$2y$10$' + encoded_salt.encode('ascii')
    )
    return crypted.decode('ascii')


def hash_password_v3(password: bytes, salt: bytes, modulus: bytes) -> bytes:
    """Derive the SRP private exponent."""
    crypted = _bcrypt_mcf(password, salt + b'proton')
    return expand_hash(crypted.encode('ascii') + modulus)


def mailbox_password(password: bytes, key_salt_b64: str) -> str:
    """Derive the 31-character mailbox passphrase from a key salt."""
    salt_bytes = base64.standard_b64decode(key_salt_b64)
    return _bcrypt_mcf(password, salt_bytes)[-31:]


@dataclass
class Proofs:
    client_ephemeral: bytes
    client_proof: bytes
    expected_server_proof: bytes


def generate_proofs(
    username: str,
    password: bytes,
    salt_b64: str,
    modulus_b64: str,
    server_ephemeral_b64: str,
    bit_length: int = 2048,
    client_secret: int | None = None,
) -> Proofs:
    """Generate SRP client proofs and the expected server proof."""
    del username
    salt = base64.standard_b64decode(salt_b64)
    modulus_bytes = base64.standard_b64decode(modulus_b64)
    server_ephemeral = base64.standard_b64decode(server_ephemeral_b64)

    n = from_wire_le(modulus_bytes)
    b = from_wire_le(server_ephemeral)
    x = from_wire_le(hash_password_v3(password, salt, modulus_bytes))
    g = 2
    k = from_wire_le(expand_hash(to_wire_le(g, bit_length) + to_wire_le(n, bit_length))) % n
    a = client_secret if client_secret is not None else secrets.randbits(256) | (1 << 255)
    big_a = pow(g, a, n)
    a_wire = to_wire_le(big_a, bit_length)
    b_wire = to_wire_le(b, bit_length)
    u = from_wire_le(expand_hash(a_wire + b_wire))
    base = (b - k * pow(g, x, n)) % n
    exponent = (u * x + a) % (n - 1)
    s = pow(base, exponent, n)
    s_wire = to_wire_le(s, bit_length)
    client_proof = expand_hash(a_wire + b_wire + s_wire)
    server_proof = expand_hash(a_wire + client_proof + s_wire)
    return Proofs(
        client_ephemeral=a_wire,
        client_proof=client_proof,
        expected_server_proof=server_proof,
    )
