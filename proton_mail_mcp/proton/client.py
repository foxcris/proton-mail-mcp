"""HTTP client for Proton Mail and core APIs."""

from __future__ import annotations

import base64
import secrets

from curl_cffi import CurlMime
from curl_cffi import requests as creq

from .keychain import derive_mailbox_password, unlock_address_passphrase
from .login import LoginResult
from .models import ProtonApiException, UnlockedAddress

ACCOUNT_BASE = 'https://account.proton.me/api'
MAIL_BASE = 'https://mail.proton.me/api'
ACCOUNT_APP_VERSION = 'web-account@5.8.1'
MAIL_APP_VERSION = 'android-mail@7.12.14'
USER_AGENT = (
    'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 '
    '(KHTML, like Gecko) Chrome/161.0.0.0 Safari/537.36'
)
ACCEPT = 'application/vnd.protonmail.v1+json'


class ProtonClient:
    """Authenticated Proton API client with one refresh retry."""

    def __init__(self, login_result: LoginResult, session=None):
        self._login = login_result
        self._session = session or creq.Session(impersonate='chrome')
        for name, value in login_result.cookies.items():
            self._session.cookies.set(name, value)
        self.uid = login_result.uid
        self.access_token = login_result.access_token
        self.refresh_token = login_result.refresh_token

    def _headers(self, app_version: str) -> dict[str, str]:
        return {
            'Content-Type': 'application/json',
            'Accept': ACCEPT,
            'User-Agent': USER_AGENT,
            'x-pm-appversion': app_version,
            'x-pm-locale': 'en_US',
            'x-pm-uid': self.uid,
            'Authorization': f'Bearer {self.access_token}',
        }

    def _refresh(self) -> None:
        state = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b'=').decode('ascii')
        response = self._session.post(
            f'{ACCOUNT_BASE}/auth/v4/refresh',
            json={
                'UID': self.uid,
                'RefreshToken': self.refresh_token,
                'ResponseType': 'token',
                'GrantType': 'refresh_token',
                'RedirectURI': 'https://protonmail.com/upgrade',
                'State': state,
            },
            headers=self._headers(ACCOUNT_APP_VERSION),
        )
        if response.status_code != 200:
            raise ProtonApiException('auth/v4/refresh', response.status_code)
        data = response.json()
        if data.get('Code', 1000) != 1000:
            raise ProtonApiException('auth/v4/refresh', response.status_code, data.get('Code', -1))
        self.access_token = data.get('AccessToken', self.access_token)
        self.refresh_token = data.get('RefreshToken', self.refresh_token)
        self.uid = data.get('UID', self.uid)

    def _request(self, method: str, path: str, base: str = MAIL_BASE, app_version: str = MAIL_APP_VERSION, **kwargs):
        custom_headers = kwargs.pop('headers', {})
        headers = {**self._headers(app_version), **custom_headers}
        url = f'{base}/{path.lstrip("/")}'
        response = getattr(self._session, method)(url, headers=headers, **kwargs)
        if response.status_code == 401:
            self._refresh()
            headers = {**self._headers(app_version), **custom_headers}
            response = getattr(self._session, method)(url, headers=headers, **kwargs)
        if response.status_code < 200 or response.status_code >= 300:
            api_code = -1
            try:
                error_data = response.json()
                if isinstance(error_data, dict):
                    api_code = error_data.get('Code', -1)
            except Exception:
                pass
            raise ProtonApiException(f'{method.upper()} {path}', response.status_code, api_code)
        if response.status_code == 204 or not response.content:
            return {}
        data = response.json()
        if isinstance(data, dict) and data.get('Code', 1000) != 1000:
            # CHANGED: batch endpoints return per-item Responses; trust those over the aggregate code
            responses = data.get('Responses')
            if isinstance(responses, list) and responses:
                failed = [
                    item for item in responses
                    if isinstance(item, dict) and (item.get('Response') or {}).get('Code', 1000) != 1000
                ]
                if not failed:
                    return data
            raise ProtonApiException(f'{method.upper()} {path}', response.status_code, data.get('Code', -1))
        return data

    def unlock_addresses(self, mailbox_password: str) -> list[UnlockedAddress]:
        """Unlock all address private keys for mail decryption and signing."""
        user_data = self._request('get', 'core/v4/users', ACCOUNT_BASE, ACCOUNT_APP_VERSION)
        user = user_data.get('User', {})
        user_keys = user.get('Keys', [])
        primary_key = next((key for key in user_keys if key.get('Primary') == 1), user_keys[0] if user_keys else None)
        if not primary_key or not primary_key.get('PrivateKey'):
            raise ProtonApiException('core/v4/users no private user key')

        salt_data = self._request('get', 'core/v4/keys/salts', ACCOUNT_BASE, ACCOUNT_APP_VERSION)
        salts = salt_data.get('KeySalts', []) or [
            {'ID': key_id, 'KeySalt': salt} for key_id, salt in self._login.key_salts
        ]
        salt = next(
            (item for item in salts if item.get('ID') == primary_key.get('ID')),
            salts[0] if salts else None,
        )
        if not salt or not salt.get('KeySalt'):
            raise ProtonApiException('core/v4/keys/salts no key salt')
        mailbox_pass = derive_mailbox_password(mailbox_password, salt['KeySalt'])

        address_data = self._request('get', 'core/v4/addresses', ACCOUNT_BASE, ACCOUNT_APP_VERSION)
        unlocked: list[UnlockedAddress] = []
        for address in address_data.get('Addresses', []):
            for key in address.get('Keys', []):
                if not key.get('PrivateKey') or not key.get('Token'):
                    continue
                passphrase = unlock_address_passphrase(
                    primary_key['PrivateKey'], key['Token'], mailbox_pass
                )
                unlocked.append(
                    UnlockedAddress(
                        id=address.get('ID', ''),
                        email=address.get('Email', ''),
                        private_key=key['PrivateKey'],
                        passphrase=passphrase,
                        public_key=key.get('PublicKey', ''),
                    )
                )
        if not unlocked:
            raise ProtonApiException('core/v4/addresses no unlockable address keys')
        return unlocked

    def list_messages(
        self,
        folder_id: str | None = None,
        query: str | None = None,
        page: int = 0,
        limit: int = 50,
        from_addr: str | None = None,  # CHANGED: extended search filters
        to_addr: str | None = None,
        subject: str | None = None,
        begin: int | None = None,
        end: int | None = None,
    ) -> list[dict]:
        params = {'Page': page, 'PageSize': limit, 'Sort': 'Time', 'Desc': 1}
        if folder_id is not None:
            params['LabelID'] = folder_id
        if query:
            params['Keyword'] = query
        if from_addr:
            params['From'] = from_addr
        if to_addr:
            params['To'] = to_addr
        if subject:
            params['Subject'] = subject
        if begin is not None:
            params['Begin'] = begin
        if end is not None:
            params['End'] = end
        data = self._request('get', 'mail/v4/messages', params=params)
        return data.get('Messages', [])

    def get_message(self, message_id: str) -> dict:
        data = self._request('get', f'mail/v4/messages/{message_id}')
        return data.get('Message', data)

    def mark_messages(self, message_ids: list[str], read: bool = True) -> None:
        operation = 'read' if read else 'unread'
        self._request('put', f'mail/v4/messages/{operation}', json={'IDs': message_ids})

    def label_messages(self, message_ids: list[str], label_id: str) -> None:
        self._request(
            'put',
            'mail/v4/messages/label',
            json={'Action': 1, 'IDs': message_ids, 'LabelID': label_id},
        )

    def unlabel_messages(self, message_ids: list[str], label_id: str) -> None:
        self._request(
            'put',
            'mail/v4/messages/unlabel',
            json={'IDs': message_ids, 'LabelID': label_id},
        )

    def move_messages(self, message_ids: list[str], folder_id: str) -> None:
        self.label_messages(message_ids, folder_id)

    def delete_messages(self, message_ids: list[str]) -> None:
        # CHANGED: permanent delete (batch endpoint, not DELETE /messages/{id})
        self._request('put', 'mail/v4/messages/delete', json={'IDs': message_ids})

    def get_labels(self, label_type: int) -> list[dict]:
        data = self._request('get', 'core/v4/labels', ACCOUNT_BASE, ACCOUNT_APP_VERSION, params={'Type': label_type})
        return data.get('Labels', [])

    def create_label(self, name: str, color: str, label_type: int = 1, parent_id: str | None = None) -> dict:
        # CHANGED: parent_id for nested folders
        body: dict = {'Name': name, 'Color': color, 'Type': label_type}
        if parent_id:
            body['ParentID'] = parent_id
        data = self._request(
            'post',
            'core/v4/labels',
            ACCOUNT_BASE,
            ACCOUNT_APP_VERSION,
            json=body,
        )
        return data.get('Label', data)

    def update_label(self, label_id: str, name: str, color: str) -> dict:
        # CHANGED: rename folders/labels
        data = self._request(
            'put',
            f'core/v4/labels/{label_id}',
            ACCOUNT_BASE,
            ACCOUNT_APP_VERSION,
            json={'Name': name, 'Color': color},
        )
        return data.get('Label', data)

    def delete_label(self, label_id: str) -> None:
        self._request('delete', f'core/v4/labels/{label_id}', ACCOUNT_BASE, ACCOUNT_APP_VERSION)

    def get_filters(self) -> list[dict]:
        data = self._request('get', 'mail/v4/filters')
        return data.get('Filters', [])

    def create_filter(self, name: str, sieve: str | None = None, tree: dict | None = None, status: int = 1, version: int = 2) -> dict:
        data = self._request(
            'post',
            'mail/v4/filters',
            json={
                'Name': name,
                'Status': status,
                'Version': version,
                'Simple': None,
                'Tree': tree,
                'Sieve': sieve,
            },
        )
        return data.get('Filter', data)

    def delete_filter(self, filter_id: str) -> None:
        self._request('delete', f'mail/v4/filters/{filter_id}')

    def get_public_keys(self, email: str) -> dict:
        return self._request(
            'get', 'core/v4/keys/all', ACCOUNT_BASE, ACCOUNT_APP_VERSION,
            params={'Email': email, 'InternalOnly': 1},
        )

    def upload_attachment(
        self,
        filename: str,
        mime_type: str,
        key_packets_b64: str,
        data_packets: bytes,
        message_id: str | None = None,
        signature: bytes | None = None,
    ) -> dict:
        # CHANGED: upload is multipart/form-data with binary packets, not JSON
        # (reference: hydroxide CreateAttachment; Signature per WebClient attachmentUploader)
        headers = self._headers(MAIL_APP_VERSION)
        headers.pop('Content-Type', None)  # multipart boundary must set it
        multipart = CurlMime()
        multipart.addpart(name='Filename', data=filename)
        multipart.addpart(name='MIMEType', data=mime_type)
        if message_id:
            multipart.addpart(name='MessageID', data=message_id)
        multipart.addpart(
            name='KeyPackets', filename='KeyPackets.pgp',
            content_type='application/octet-stream',
            data=base64.b64decode(key_packets_b64),
        )
        multipart.addpart(
            name='DataPacket', filename='DataPacket.pgp',
            content_type='application/octet-stream',
            data=data_packets,
        )
        if signature:
            multipart.addpart(
                name='Signature', filename='Signature.pgp',
                data=signature,
            )
        response = self._session.post(
            f'{MAIL_BASE}/mail/v4/attachments', headers=headers, multipart=multipart
        )
        if response.status_code < 200 or response.status_code >= 300:
            api_code = -1
            try:
                error_data = response.json()
                if isinstance(error_data, dict):
                    api_code = error_data.get('Code', -1)
            except Exception:
                pass
            raise ProtonApiException('POST mail/v4/attachments', response.status_code, api_code)
        try:
            payload = response.json()
        except Exception:
            raise ProtonApiException('POST mail/v4/attachments', response.status_code)
        if isinstance(payload, dict) and payload.get('Code', 1000) != 1000:
            raise ProtonApiException('POST mail/v4/attachments', response.status_code, payload.get('Code', -1))
        return (payload.get('Attachment') or {}) if isinstance(payload, dict) else {}

    def get_attachment_blob(self, attachment_id: str) -> bytes:
        # CHANGED: blob endpoint is GET mail/v4/attachments/{id} (no /blob suffix)
        response = self._session.get(
            f'{MAIL_BASE}/mail/v4/attachments/{attachment_id}',
            headers=self._headers(MAIL_APP_VERSION),
        )
        if response.status_code < 200 or response.status_code >= 300:
            raise ProtonApiException(
                f'get attachment blob {attachment_id}', response.status_code
            )
        return response.content

    def create_draft(self, message: dict, parent_id: str | None = None, action: int | None = None) -> dict:
        payload: dict = {'Message': message, 'AttachmentKeyPackets': {}}
        if parent_id:
            payload['ParentID'] = parent_id
        if action is not None:
            payload['Action'] = action
        data = self._request(
            'post', 'mail/v4/messages', json=payload
        )
        return data.get('Message', data)

    def update_draft(self, message_id: str, message: dict) -> dict:
        # CHANGED: edit an existing draft
        data = self._request(
            'put', f'mail/v4/messages/{message_id}', json={'Message': message, 'AttachmentKeyPackets': {}}
        )
        return data.get('Message', data)

    def send_draft(self, message_id: str, packages: list[dict]) -> None:
        self._request(
            'post',
            f'mail/v4/messages/{message_id}',
            json={'Packages': packages, 'AutoSaveContacts': 0},  # CHANGED: API requires int, not bool
        )

    def close(self) -> None:
        self._session.close()
