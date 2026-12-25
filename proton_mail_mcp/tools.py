"""MCP tools for reading and managing Proton Mail."""

from __future__ import annotations

import base64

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
    'mail_list_attachments',
    'mail_get_attachment',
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
    'mail_delete',
    'mail_star',
    'mail_create_folder',
    'mail_rename_folder',
    'mail_delete_folder',
    'mail_reply',
    'mail_forward',
    'mail_update_draft',
    'mail_send_draft',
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

    def list_messages(
        self,
        folder_id: str | None = '0',
        query: str | None = None,
        page: int = 0,
        limit: int = 50,
        from_addr: str | None = None,  # CHANGED: pass-through of extended search filters
        to_addr: str | None = None,
        subject: str | None = None,
        begin: int | None = None,
        end: int | None = None,
    ) -> list[dict]:
        return [
            self._message_view(message)
            for message in self.client.list_messages(
                folder_id, query, page, limit,
                from_addr=from_addr, to_addr=to_addr, subject=subject, begin=begin, end=end,
            )
        ]

    def get_message(self, message_id: str) -> dict:
        return self._message_view(self.client.get_message(message_id), include_body=True)

    def search_messages(
        self,
        query: str,
        folder_id: str | None = None,
        limit: int = 50,
        from_addr: str | None = None,  # CHANGED: extended search filters
        to_addr: str | None = None,
        subject: str | None = None,
        begin: int | None = None,
        end: int | None = None,
    ) -> list[dict]:
        return self.list_messages(
            folder_id, query, 0, limit,
            from_addr=from_addr, to_addr=to_addr, subject=subject, begin=begin, end=end,
        )

    def star_messages(self, message_ids: list[str], star: bool = True) -> str:
        # CHANGED: star/unstar via the Starred system label
        starred_id = self._starred_label_id()
        if star:
            self.client.label_messages(message_ids, starred_id)
        else:
            self.client.unlabel_messages(message_ids, starred_id)
        return starred_id
        if star:
            self.client.label_messages(message_ids, starred_id)
        else:
            self.client.unlabel_messages(message_ids, starred_id)
        return starred_id

    def _starred_label_id(self) -> str:
        for label in self.labels(4):
            if label.get('Name') == 'Starred':
                return label.get('ID', '10')
        return '10'  # UNSURE: fallback to the commonly documented Starred ID

    def _default_color(self) -> str:
        # CHANGED: Proton rejects free-form colors; reuse an existing one
        for label_type in (1, 3, 4):
            for label in self.labels(label_type):
                if label.get('Color'):
                    return label['Color']
        raise ValueError('no existing label color found; pass an explicit Proton palette color')

    def create_folder(self, name: str, color: str | None = None, parent_id: str | None = None) -> dict:
        # CHANGED: folder management (Type 3)
        self.require_write()
        return self.client.create_label(name, color or self._default_color(), 3, parent_id)

    def rename_folder(self, folder_id: str, name: str, color: str | None = None) -> dict:
        self.require_write()
        return self.client.update_label(folder_id, name, color or self._default_color())

    def delete_folder(self, folder_id: str) -> None:
        self.require_write()
        self.client.delete_label(folder_id)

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

    def _draft_message(
        self,
        sender,
        to: list[str],
        cc: list[str],
        bcc: list[str],
        subject: str,
        body: str,
        body_format: str,
    ) -> dict:
        # CHANGED: extracted so create_draft, update_draft and reply share one builder
        mime_type = 'text/html' if body_format == 'html' else 'text/plain'
        return {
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

    def _draft_id(self, draft: dict) -> str:
        metadata = draft.get('Metadata', {})
        message_id = metadata.get('ID') or draft.get('ID') or draft.get('MessageID')
        if not message_id:
            raise ProtonApiException('create draft missing message ID')
        return message_id

    def _recipient_preferences(self, recipient_emails: list[str], allow_cleartext: bool = False) -> list[RecipientPreference]:
        # CHANGED: extracted from send_email, shared with send_draft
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
        return recipients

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

        message = self._draft_message(sender, to, cc, bcc, subject, body, body_format)  # CHANGED: shared builder
        draft = self.client.create_draft(message)
        return {'id': self._draft_id(draft), 'draft': True, 'to': to, 'subject': subject}

    def update_draft(
        self,
        draft_id: str,
        from_address: str,
        to: list[str],
        subject: str,
        body: str,
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
        body_format: str = 'text',
    ) -> dict:
        # CHANGED: edit an existing draft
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

        message = self._draft_message(sender, to, cc, bcc, subject, body, body_format)
        draft = self.client.update_draft(draft_id, message)
        return {'id': self._draft_id(draft) or draft_id, 'draft': True, 'to': to, 'subject': subject}

    def send_draft(self, draft_id: str) -> dict:
        # CHANGED: send an existing draft by decrypting its body and building packages
        self.require_write()
        raw = self.client.get_message(draft_id)
        sender = self._resolve_sender()
        body_mime = raw.get('MIMEType', 'text/plain')
        body, mime_type = self.crypto.decrypt_body(raw.get('Body', ''), body_mime)
        to = [entry.get('Address', '') for entry in raw.get('ToList', []) if entry.get('Address')]
        cc = [entry.get('Address', '') for entry in raw.get('CCList', []) if entry.get('Address')]
        bcc = [entry.get('Address', '') for entry in raw.get('BCCList', []) if entry.get('Address')]
        recipient_emails = list(dict.fromkeys([*to, *cc, *bcc]))
        if not recipient_emails:
            raise ValueError('draft has no recipients')
        recipients = self._recipient_preferences(recipient_emails)
        if raw.get('Attachments'):
            # CHANGED: attachment session keys of existing drafts cannot be recovered
            # from KeyPackets with PGPym; sending drafts with attachments is unsupported
            raise ValueError('sending drafts with attachments is not supported')
        package = self.crypto.build_package(body, mime_type, sender, recipients, sign=True)
        self.client.send_draft(draft_id, [package])
        return {'id': draft_id, 'sent': True, 'to': to}

    def list_attachments(self, message_id: str) -> list[dict]:
        # CHANGED: attachment metadata for one message
        raw = self.client.get_message(message_id)
        return [
            {
                'id': attachment.get('ID', ''),
                'name': attachment.get('Name', ''),
                'size': attachment.get('Size'),
                'mime_type': attachment.get('MIMEType', ''),
            }
            for attachment in raw.get('Attachments') or []
        ]

    def get_attachment(self, message_id: str, attachment_id: str) -> dict:
        # CHANGED: decrypt one attachment to base64 content
        raw = self.client.get_message(message_id)
        attachment = next(
            (att for att in raw.get('Attachments') or [] if att.get('ID') == attachment_id),
            None,
        )
        if attachment is None or not attachment.get('KeyPackets'):
            raise ValueError(f'attachment {attachment_id} not found on message {message_id}')
        blob = self.client.get_attachment_blob(attachment_id)
        content = self.crypto.decrypt_attachment(attachment['KeyPackets'], blob)
        return {
            'id': attachment_id,
            'name': attachment.get('Name', ''),
            'mime_type': attachment.get('MIMEType', ''),
            'size': len(content),
            'content_base64': base64.b64encode(content).decode('ascii'),
        }

    def reply_message(
        self,
        message_id: str,
        from_address: str,
        body: str,
        reply_all: bool = False,
        body_format: str = 'text',
        subject: str | None = None,
    ) -> dict:
        # CHANGED: reply/reply-all as a draft linked to the original message
        self.require_write()
        if body_format not in {'text', 'html'}:
            raise ValueError('body_format must be text or html')
        sender = self._resolve_sender()
        if from_address != sender.email:
            raise ValueError('from_address must match an unlocked Proton address')
        original = self.client.get_message(message_id)
        original_subject = original.get('Subject', '')
        reply_subject = subject or (original_subject if original_subject.lower().startswith('re:') else f'Re: {original_subject}')
        to = [entry.get('Address', '') for entry in [original.get('Sender') or {}] if entry.get('Address')]
        cc = (
            [entry.get('Address', '') for entry in original.get('CCList', []) if entry.get('Address')]
            if reply_all else []
        )
        if not to:
            raise ValueError('original message has no reply address')
        message = self._draft_message(sender, to, cc, [], reply_subject, body, body_format)
        action = 1 if reply_all else 0
        draft = self.client.create_draft(message, parent_id=message_id, action=action)
        return {'id': self._draft_id(draft), 'draft': True, 'to': to, 'subject': reply_subject, 'in_reply_to': message_id}

    def forward_message(
        self,
        message_id: str,
        from_address: str,
        to: list[str],
        body: str = '',
        body_format: str = 'text',
        subject: str | None = None,
    ) -> dict:
        # CHANGED: forward as a draft linked to the original message (attachments not included)
        self.require_write()
        if body_format not in {'text', 'html'}:
            raise ValueError('body_format must be text or html')
        sender = self._resolve_sender()
        if from_address != sender.email:
            raise ValueError('from_address must match an unlocked Proton address')
        original = self.client.get_message(message_id)
        original_subject = original.get('Subject', '')
        fwd_subject = subject or (original_subject if original_subject.lower().startswith('fwd:') else f'Fwd: {original_subject}')
        if not to:
            raise ValueError('at least one recipient is required')
        message = self._draft_message(sender, to, [], [], fwd_subject, body, body_format)
        draft = self.client.create_draft(message, parent_id=message_id, action=2)
        return {'id': self._draft_id(draft), 'draft': True, 'to': to, 'subject': fwd_subject, 'forwarded_from': message_id}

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
        attachments: list[dict] | None = None,
        sign: bool = True,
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
        recipients = self._recipient_preferences(recipient_emails, allow_cleartext)  # CHANGED: shared helper

        # CHANGED: encrypt attachments up front, upload after draft creation
        prepared: list[dict] = []  # {'name','mime','key_packets','data','session_key','signature'}
        for attachment in attachments or []:
            name = attachment.get('name', '')
            content_b64 = attachment.get('content_base64', '')
            if not name or not content_b64:
                raise ValueError('each attachment needs name and content_base64')
            try:
                content = base64.b64decode(content_b64)
            except Exception as error:
                raise ValueError(f'attachment {name}: content_base64 is not valid base64') from error
            mime = attachment.get('mime_type') or 'application/octet-stream'
            key_packets, data_packet, session_key = self.crypto.encrypt_attachment(content, sender)
            # CHANGED: Proton requires per-attachment signatures on signed messages
            # (API 2011 'missing signature'); detached signature over the raw data,
            # sent as the multipart 'Signature' field (per WebClient attachmentUploader)
            signature = self.crypto.sign_attachment(content, sender) if sign else None
            prepared.append({
                'name': name, 'mime': mime, 'key_packets': key_packets,
                'data': data_packet, 'session_key': session_key,
                'signature': signature, 'size': len(content),
            })

        mime_type = 'text/html' if body_format == 'html' else 'text/plain'

        message = self._draft_message(sender, to, cc, bcc, subject, body, body_format)  # CHANGED: shared builder
        if prepared:
            message['Attachments'] = [
                {
                    'Name': item['name'],
                    'Size': item['size'],
                    'MIMEType': item['mime'],
                    'KeyPackets': item['key_packets'],
                }
                for item in prepared
            ]
        draft = self.client.create_draft(message)
        message_id = self._draft_id(draft)  # CHANGED: shared helper

        # CHANGED: upload with the draft ID; use the server-assigned attachment IDs
        attachment_keys: dict[str, bytes] = {}
        uploaded_names: list[str] = []
        for item in prepared:
            uploaded = self.client.upload_attachment(
                item['name'], item['mime'], item['key_packets'], item['data'], message_id,
                signature=item['signature'],
            )
            att_id = uploaded.get('ID') or uploaded.get('id')
            if not att_id:
                raise ProtonApiException(f'upload attachment {item["name"]} missing ID')
            attachment_keys[att_id] = item['session_key']
            uploaded_names.append(item['name'])

        package = self.crypto.build_package(
            body, mime_type, sender, recipients,
            attachment_keys=attachment_keys or None, sign=sign,
        )
        self.client.send_draft(message_id, [package])
        return {'id': message_id, 'sent': True, 'signed': sign, 'attachments': uploaded_names}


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
    async def mail_search(
        query: str,
        folder_id: str | None = None,
        limit: int = 50,
        from_addr: str | None = None,
        to_addr: str | None = None,
        subject: str | None = None,
        begin: int | None = None,
        end: int | None = None,
    ) -> list[dict]:
        """Search messages by keyword with optional sender/subject/date filters (unix timestamps)."""
        return service.search_messages(query, folder_id, limit, from_addr, to_addr, subject, begin, end)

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

    @mcp.tool
    async def mail_list_attachments(message_id: str) -> list[dict]:
        """List attachment metadata of one message."""
        return service.list_attachments(message_id)

    @mcp.tool
    async def mail_get_attachment(message_id: str, attachment_id: str) -> dict:
        """Read one attachment; content is returned base64-encoded."""
        return service.get_attachment(message_id, attachment_id)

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
        attachments: list[dict] | None = None,
        sign: bool = True,
    ) -> dict:
        """Send a text or HTML email using Proton encrypted packages.

        attachments: list of {'name': str, 'content_base64': str, 'mime_type'?: str}.
        The message is signed with the sender key by default (sign=False to skip).
        """
        return service.send_email(from_address, to, subject, body, cc, bcc, body_format, allow_cleartext, attachments, sign)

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

    @mcp.tool
    async def mail_delete(message_ids: list[str]) -> dict:
        """Permanently delete messages (not recoverable)."""
        service.require_write()
        service.client.delete_messages(message_ids)
        return {'deleted': message_ids}

    @mcp.tool
    async def mail_star(message_ids: list[str], star: bool = True) -> dict:
        """Star or unstar messages."""
        starred_id = service.star_messages(message_ids, star)
        return {'updated': message_ids, 'starred': star, 'label_id': starred_id}

    @mcp.tool
    async def mail_create_folder(name: str, color: str | None = None, parent_id: str | None = None) -> dict:
        """Create a mail folder, optionally nested under parent_id."""
        return service.create_folder(name, color, parent_id)

    @mcp.tool
    async def mail_rename_folder(folder_id: str, name: str, color: str | None = None) -> dict:
        """Rename a mail folder."""
        return service.rename_folder(folder_id, name, color)

    @mcp.tool
    async def mail_delete_folder(folder_id: str) -> dict:
        """Delete a mail folder (messages inside are moved to trash by Proton)."""
        service.require_write()
        service.client.delete_label(folder_id)
        return {'deleted': folder_id}

    @mcp.tool
    async def mail_reply(
        message_id: str,
        from_address: str,
        body: str,
        reply_all: bool = False,
        body_format: str = 'text',
        subject: str | None = None,
    ) -> dict:
        """Reply to a message as a draft (reply_all includes CC recipients). Send it with mail_send_draft."""
        return service.reply_message(message_id, from_address, body, reply_all, body_format, subject)

    @mcp.tool
    async def mail_forward(
        message_id: str,
        from_address: str,
        to: list[str],
        body: str = '',
        body_format: str = 'text',
        subject: str | None = None,
    ) -> dict:
        """Forward a message as a draft (attachments are not included). Send it with mail_send_draft."""
        return service.forward_message(message_id, from_address, to, body, body_format, subject)

    @mcp.tool
    async def mail_update_draft(
        draft_id: str,
        from_address: str,
        to: list[str],
        subject: str,
        body: str,
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
        body_format: str = 'text',
    ) -> dict:
        """Edit an existing draft."""
        return service.update_draft(draft_id, from_address, to, subject, body, cc, bcc, body_format)

    @mcp.tool
    async def mail_send_draft(draft_id: str) -> dict:
        """Send an existing draft."""
        return service.send_draft(draft_id)
