"""Proton SRP login using the verified curl-cffi browser flow."""

from __future__ import annotations

import base64
import hashlib
import hmac
import struct
import time
from dataclasses import dataclass, field

from curl_cffi import requests as creq

from . import srp
from .models import ProtonApiException

BASE = 'https://account.proton.me/api'
USER_AGENT = (
    'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 '
    '(KHTML, like Gecko) Chrome/161.0.0.0 Safari/537.36'
)
APP_VERSION = 'web-account@5.8.1'
ACCEPT = 'application/vnd.protonmail.v1+json'


@dataclass
class LoginResult:
    uid: str
    user_id: str
    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)
    scopes: list[str] = field(default_factory=list)
    cookies: dict[str, str] = field(default_factory=dict, repr=False)
    key_salts: list[tuple[str, str]] = field(default_factory=list, repr=False)


def _b64e(data: bytes) -> str:
    return base64.standard_b64encode(data).decode('ascii')


def _extract_clearsign(clearsign: str) -> str:
    lines = clearsign.splitlines()
    start = next(
        (i for i, line in enumerate(lines) if line == '-----BEGIN PGP SIGNATURE-----'),
        len(lines),
    )
    body = [
        line
        for line in lines[:start]
        if line.strip()
        and not line.startswith('-----')
        and not line.startswith('Hash:')
        and not line.startswith('Comment:')
    ]
    return ''.join(body)


def _headers() -> dict[str, str]:
    return {
        'Content-Type': 'application/json',
        'Accept': ACCEPT,
        'User-Agent': USER_AGENT,
        'x-pm-appversion': APP_VERSION,
        'x-pm-locale': 'en_US',
        'Referer': 'https://calendar.proton.me/login',
        'sec-ch-ua': '"Chromium";v="161", "Not;A=Brand";v="24"',
        'sec-ch-ua-mobile': '?0',
        'sec-ch-ua-platform': '"Linux"',
    }


def _check(response, operation: str) -> dict:
    if response.status_code != 200:
        raise ProtonApiException(operation, response.status_code)
    data = response.json()
    if data.get('Code', 1000) != 1000:
        raise ProtonApiException(operation, response.status_code, data.get('Code', -1))
    return data


def totp_code(seed_base32: str, timestamp: int | None = None) -> str:
    """Generate an RFC 6238 TOTP code without logging the seed."""
    normalized = seed_base32.strip().replace(' ', '').upper()
    key = base64.b32decode(normalized + '=' * (-len(normalized) % 8))
    ts = int(timestamp if timestamp is not None else time.time()) // 30
    message = struct.pack('>Q', ts)
    digest = hmac.new(key, message, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = struct.unpack('>I', digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return f'{code % 1_000_000:06d}'


def login(username: str, password: str, totp_seed: str = '') -> LoginResult:
    """Perform the Proton SRP and optional 2FA login flow."""
    client = creq.Session(impersonate='chrome')
    headers = _headers()

    response = client.post(
        f'{BASE}/auth/v4/sessions',
        json={},
        headers={**headers, 'x-enforce-unauthsession': 'true'},
    )
    data = _check(response, 'auth/v4/sessions')
    uid = data.get('UID', '')
    access_token = data.get('AccessToken', '')
    refresh_token = data.get('RefreshToken', '')
    if not uid:
        raise ProtonApiException('auth/v4/sessions missing UID')

    response = client.post(
        f'{BASE}/auth/v4/cookies',
        json={
            'UID': uid,
            'ResponseType': 'token',
            'GrantType': 'refresh_token',
            'RefreshToken': refresh_token,
            'RedirectURI': 'https://protonmail.com',
            'Persistent': 0,
            'State': 'test',
        },
        headers={**headers, 'x-pm-uid': uid, 'Authorization': f'Bearer {access_token}'},
    )
    _check(response, 'auth/v4/cookies')

    response = client.post(
        f'{BASE}/auth/v4/info',
        json={'Username': username, 'Intent': 'Auto'},
        headers={**headers, 'x-pm-uid': uid},
    )
    data = _check(response, 'auth/v4/info')
    modulus = _extract_clearsign(data['Modulus'])
    proofs = srp.generate_proofs(
        username=username,
        password=password.encode('utf-8'),
        salt_b64=data['Salt'],
        modulus_b64=modulus,
        server_ephemeral_b64=data['ServerEphemeral'],
    )

    srp_session = data['SRPSession']
    response = client.post(
        f'{BASE}/core/v4/auth',
        json={
            'Username': username,
            'ClientEphemeral': _b64e(proofs.client_ephemeral),
            'ClientProof': _b64e(proofs.client_proof),
            'SRPSession': data['SRPSession'],
            'PersistentCookies': 0,
        },
        headers={**headers, 'x-pm-uid': uid, 'Authorization': f'Bearer {access_token}'},
    )
    data = _check(response, 'core/v4/auth')
    scopes = data.get('Scopes', [])
    user_id = data.get('UserID', '')
    two_factor = data.get('TwoFactor', 0) or data.get('2FA', {}).get('Enabled', 0)

    if two_factor == 1:
        if not totp_seed:
            raise ProtonApiException('2FA required but TOTP_SEED is not configured')
        response = client.post(
            f'{BASE}/auth/v4/2fa',
            json={'TwoFactorCode': totp_code(totp_seed), 'SRPSession': srp_session},
            headers={**headers, 'x-pm-uid': uid, 'Authorization': f'Bearer {access_token}'},
        )
        data = _check(response, 'auth/v4/2fa')
        scopes = data.get('Scopes', scopes)

    key_salts: list[tuple[str, str]] = []
    try:
        response = client.get(
            f'{BASE}/core/v4/keys/salts',
            headers={**headers, 'x-pm-uid': uid},
        )
        if response.status_code == 200:
            salts = response.json().get('KeySalts', [])
            key_salts = [
                (item.get('ID', ''), item.get('KeySalt', ''))
                for item in salts
                if item.get('KeySalt')
            ]
    except Exception:
        pass

    cookies = {cookie.name: cookie.value for cookie in client.cookies.jar}
    return LoginResult(
        uid=uid,
        user_id=user_id,
        access_token=access_token,
        refresh_token=refresh_token,
        scopes=scopes,
        cookies=cookies,
        key_salts=key_salts,
    )
