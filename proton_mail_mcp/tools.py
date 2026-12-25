"""MCP tools for reading and managing Proton Mail."""

from __future__ import annotations

from .config import Settings
from .proton.client import ProtonClient
from .proton.crypto import CryptoError, MailCrypto
from .proton.login import login
from .proton.models import ProtonApiException, RecipientPreference

READ_TOOL_NAMES = {
    'mail_list',
    'mail_get',
    'mail_search',
    'mail_list_folders',
    'mail_list_tags',
    'mail_list_filters',
}
WRITE_TOOL_NAMES = {
    'mail_send',
    'mail_create_draft',
    'mail_mark_read',
    'mail_move',
    'mail_tag',
    'mail_create_tag',
    'mail_delete_tag',
    'mail_create_filter',
    'mail_delete_filter',
    'mail_archive',
    'mail_spam',
}


class MailService:
    """Lazy Proton session and mail operations used by MCP tools."""

    def __init__(self, settings: Settings, client: ProtonClient | None = None, crypto: MailCrypto | None = None):
        self.settings = settings
        self._client = client
        self._crypto = crypto
        self._label_cache: dict[int, list[dict]] = {}

    @property
    def client(self) -> ProtonClient:
        if self._client is None:
            result = login(
                self.settings.proton_username,
                self.settings.proton_password,
                self.settings.totp_seed,
            )
            self._client = ProtonClient(result)
        return self._client

    @property
    def crypto(self) -> MailCrypto:
        if self._crypto is None:
            self._crypto = MailCrypto(self.client.unlock_addresses(self.settings.mailbox_password))
        return self._crypto

    def require_write(self) -> None:
        if self.settings.mcp_read_only:
            raise PermissionError('read-only mode: write operations are disabled')

    def labels(self, label_type: int) -> list[dict]:
        if label_type not in self._label_cache:
            self._label_cache[label_type] = self.client.get_labels(label_type)
        return self._label_cache[label_type]

    def _message_view(self, message: dict, include_body: bool = False) -> dict:
        metadata = message.get('Metadata', message)
        raw_body = message.get('Body', '')  # CHANGED: Body is a string (PGP/MIME block), not a dict
        label_ids = metadata.get('LabelIDs', metadata.get('LabelIds', []))
        tag_names = {label.get('ID'): label.get('Name', '') for label in self.labels(1)}
        view = {
            'id': metadata.get('ID', metadata.get('Id', '')),
            'subject': metadata.get('Subject', ''),
            'from': metadata.get('Sender', {}),
            'to': metadata.get('ToList', []),
            'cc': metadata.get('CCList', []),
            'bcc': metadata.get('BCCList', []),
            'labels': label_ids,
            'tags': [
                {'id': label_id, 'name': tag_names[label_id]}
                for label_id in label_ids
                if label_id in tag_names
            ],
            'unread': metadata.get('Unread'),
            'time': metadata.get('Time'),
        }
        if include_body:
            body_mime = metadata.get('MIMEType', 'text/plain')  # CHANGED: MIME type lives on the message metadata
            view['body'] = ''
            view['mime_type'] = body_mime
            if raw_body:
                try:
                    view['body'], view['mime_type'] = self.crypto.decrypt_body(raw_body, body_mime)
                except CryptoError as error:
                    view['decryption_error'] = str(error)
        return view

    def list_messages(self, folder_id: str | None = '0', query: str | None = None, page: int = 0, limit: int = 50) -> list[dict]:
        return [
            self._message_view(message)
            for message in self.client.list_messages(folder_id, query, page, limit)
        ]

    def get_message(self, message_id: str) -> dict:
        return self._message_view(self.client.get_message(message_id), include_body=True)

    def search_messages(self, query: str, folder_id: str | None = None, limit: int = 50) -> list[dict]:
        return self.list_messages(folder_id, query, 0, limit)

    def list_folders(self) -> list[dict]:
        items = [
            {
                'id': label.get('ID', ''),
                'name': label.get('Name', ''),
                'type': label.get('Type', 3),
                'parent_id': label.get('ParentID'),
                'path': label.get('Path', ''),
                'children': [],
            }
            for label in [*self.client.get_labels(3), *self.client.get_labels(4)]
        ]
        nodes = {item['id']: item for item in items}
        roots = []
        for item in items:
            parent = nodes.get(item.get('parent_id'))
            if parent is not None and parent is not item:
                parent['children'].append(item)
            else:
                roots.append(item)
        return roots

    def _resolve_sender(self):
        # CHANGED: extracted from send_email so create_draft shares the same validation
        addresses = self.crypto.addresses
        sender = next(
            (address for address in addresses if address.email == self.settings.proton_address_email),
            addresses[0] if addresses else None,
        )
        if sender is None or (self.settings.proton_address_email and sender.email != self.settings.proton_address_email):
            raise ValueError('configured Proton address was not found')
        return sender

    def create_draft(
        self,
        from_address: str,
        to: list[str],
        subject: str,
        body: str,
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
        body_format: str = 'text',
    ) -> dict:
        """Prepare a mail as a draft without sending it. Recipients stay in the draft."""
        self.require_write()
        if body_format not in {'text', 'html'}:
            raise ValueError('body_format must be text or html')
        sender = self._resolve_sender()
        if from_address != sender.email:
            raise ValueError('from_address must match an unlocked Proton address')

        cc = cc or []
        bcc = bcc or []
        if not list(dict.fromkeys([*to, *cc, *bcc])):
            raise ValueError('at least one recipient is required')

        mime_type = 'text/html' if body_format == 'html' else 'text/plain'
        message = {
            'Subject': subject,
            'Unread': False,
            'Sender': {'Address': sender.email, 'Name': ''},
            'ToList': [{'Address': email, 'Name': ''} for email in to],
            'CCList': [{'Address': email, 'Name': ''} for email in cc],
            'BCCList': [{'Address': email, 'Name': ''} for email in bcc],
            'ExternalID': None,
            'DraftFlags': 262144,
            'Body': self.crypto.encrypt_draft(body, sender),
            'MIMEType': mime_type,
        }
        draft = self.client.create_draft(message)
        metadata = draft.get('Metadata', {})
        message_id = metadata.get('ID') or draft.get('ID') or draft.get('MessageID')
        if not message_id:
            raise ProtonApiException('create draft missing message ID')
        return {'id': message_id, 'draft': True, 'to': to, 'subject': subject}

    def send_email(
        self,
        from_address: str,
        to: list[str],
        subject: str,
        body: str,
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
        body_format: str = 'text',
        allow_cleartext: bool = False,
    ) -> dict:
        self.require_write()
        if body_format not in {'text', 'html'}:
            raise ValueError('body_format must be text or html')
        sender = self._resolve_sender()  # CHANGED: shared validation with create_draft
        if from_address != sender.email:
            raise ValueError('from_address must match an unlocked Proton address')

        cc = cc or []
        bcc = bcc or []
        recipient_emails = list(dict.fromkeys([*to, *cc, *bcc]))
        if not recipient_emails:
            raise ValueError('at least one recipient is required')
        recipients: list[RecipientPreference] = []
        for email in recipient_emails:
            try:
                key_data = self.client.get_public_keys(email)
                keys = key_data.get('Address', {}).get('Keys', [])
                if not keys:
                    keys = key_data.get('Unverified', {}).get('Keys', [])
                public_keys = [key['PublicKey'] for key in keys if key.get('PublicKey')]
            except ProtonApiException:
                if not allow_cleartext:
                    raise
                public_keys = []
            if not public_keys and not allow_cleartext:
                raise ValueError(f'no public key available for recipient {email}; set allow_cleartext=True explicitly')
            recipients.append(RecipientPreference(email, public_keys, allow_cleartext))

        mime_type = 'text/html' if body_format == 'html' else 'text/plain'
        draft_body = self.crypto.encrypt_draft(body, sender)
        message = {
            'Subject': subject,
            'Unread': False,
            'Sender': {'Address': sender.email, 'Name': ''},
            'ToList': [{'Address': email, 'Name': ''} for email in to],
            'CCList': [{'Address': email, 'Name': ''} for email in cc],
            'BCCList': [{'Address': email, 'Name': ''} for email in bcc],
            'ExternalID': None,
            'DraftFlags': 262144,
            'Body': draft_body,
            'MIMEType': mime_type,
        }
        draft = self.client.create_draft(message)
        metadata = draft.get('Metadata', {})
        message_id = metadata.get('ID') or draft.get('ID') or draft.get('MessageID')
        if not message_id:
            raise ProtonApiException('create draft missing message ID')
        package = self.crypto.build_package(body, mime_type, sender, recipients)
        self.client.send_draft(message_id, [package])
        return {'id': message_id, 'sent': True}


def register_tools(mcp, service: MailService, read_only: bool = False) -> None:
    """Register read tools and, unless disabled, all write tools."""

    @mcp.tool
    async def mail_list(folder_id: str = '0', query: str | None = None, page: int = 0, limit: int = 50) -> list[dict]:
        """List message metadata in a folder or label."""
        return service.list_messages(folder_id, query, page, limit)

    @mcp.tool
    async def mail_get(message_id: str) -> dict:
        """Read one message, including decrypted body and tags."""
        return service.get_message(message_id)

    @mcp.tool
    async def mail_search(query: str, folder_id: str | None = None, limit: int = 50) -> list[dict]:
        """Search messages by keyword."""
        return service.search_messages(query, folder_id, limit)

    @mcp.tool
    async def mail_list_folders() -> list[dict]:
        """List the folder hierarchy, including system folders."""
        return service.list_folders()

    @mcp.tool
    async def mail_list_tags() -> list[dict]:
        """List custom message tags."""
        return service.labels(1)

    @mcp.tool
    async def mail_list_filters() -> list[dict]:
        """List Proton filter rules."""
        return service.client.get_filters()

    if read_only:
        return

    @mcp.tool
    async def mail_send(
        from_address: str,
        to: list[str],
        subject: str,
        body: str,
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
        body_format: str = 'text',
        allow_cleartext: bool = False,
    ) -> dict:
        """Send a text or HTML email using Proton encrypted packages."""
        return service.send_email(from_address, to, subject, body, cc, bcc, body_format, allow_cleartext)

    @mcp.tool
    async def mail_create_draft(
        from_address: str,
        to: list[str],
        subject: str,
        body: str,
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
        body_format: str = 'text',
    ) -> dict:
        """Prepare a mail as a draft without sending it."""
        return service.create_draft(from_address, to, subject, body, cc, bcc, body_format)

    @mcp.tool
    async def mail_mark_read(message_ids: list[str], read: bool = True) -> dict:
        """Mark messages as read or unread."""
        service.require_write()
        service.client.mark_messages(message_ids, read)
        return {'updated': message_ids}

    @mcp.tool
    async def mail_move(message_ids: list[str], folder_id: str) -> dict:
        """Move messages to a folder."""
        service.require_write()
        service.client.move_messages(message_ids, folder_id)
        return {'updated': message_ids, 'folder_id': folder_id}

    @mcp.tool
    async def mail_tag(message_ids: list[str], tag_ids: list[str], remove: bool = False) -> dict:
        """Add or remove tags on messages."""
        service.require_write()
        for tag_id in tag_ids:
            if remove:
                service.client.unlabel_messages(message_ids, tag_id)
            else:
                service.client.label_messages(message_ids, tag_id)
        return {'updated': message_ids, 'tag_ids': tag_ids, 'removed': remove}

    @mcp.tool
    async def mail_create_tag(name: str, color: str) -> dict:
        """Create a custom message tag."""
        service.require_write()
        return service.client.create_label(name, color, 1)

    @mcp.tool
    async def mail_delete_tag(tag_id: str) -> dict:
        """Delete a custom message tag."""
        service.require_write()
        service.client.delete_label(tag_id)
        return {'deleted': tag_id}

    @mcp.tool
    async def mail_create_filter(name: str, sieve: str | None = None, tree: dict | None = None, status: int = 1, version: int = 2) -> dict:
        """Create a filter from Sieve source and/or a Tree object."""
        service.require_write()
        if not sieve and tree is None:
            raise ValueError('sieve or tree is required')
        return service.client.create_filter(name, sieve, tree, status, version)

    @mcp.tool
    async def mail_delete_filter(filter_id: str) -> dict:
        """Delete a filter rule."""
        service.require_write()
        service.client.delete_filter(filter_id)
        return {'deleted': filter_id}

    @mcp.tool
    async def mail_archive(message_ids: list[str]) -> dict:
        """Move messages to Archive."""
        service.require_write()
        service.client.move_messages(message_ids, '6')
        return {'updated': message_ids, 'folder_id': '6'}

    @mcp.tool
    async def mail_spam(message_ids: list[str]) -> dict:
        """Move messages to Spam."""
        service.require_write()
        service.client.move_messages(message_ids, '4')
        return {'updated': message_ids, 'folder_id': '4'}
