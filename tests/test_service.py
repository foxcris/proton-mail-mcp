"""MailService tests with a fake API client, mirroring the live test account:

two label categories, two nested folder levels, one message each.
"""

import pytest

from proton_mail_mcp.config import Settings
from proton_mail_mcp.proton.crypto import MailCrypto
from proton_mail_mcp.proton.models import UnlockedAddress
from proton_mail_mcp.tools import MailService

from fixtures.samples import (
    TEST_EMAIL,
    TEST_PASSPHRASE,
    full_message,
    nested_folders,
    sample_filters,
    system_folders,
    test_key,
    test_public_key,
    user_labels,
)


class FakeClient:
    """Records calls and serves fixture data, no network."""

    def __init__(self):
        self.calls: list[tuple[str, tuple, dict]] = []
        self._labels = {1: user_labels(), 3: nested_folders(), 4: system_folders()}
        self.messages = [full_message('msg-1', label_ids=['label-1'])]
        self.filters = sample_filters()
        self.attachment_blobs: dict[str, bytes] = {}

    def _record(self, name, *args, **kwargs):
        self.calls.append((name, args, kwargs))

    def get_labels(self, label_type):
        self._record('get_labels', label_type)
        return self._labels.get(label_type, [])

    def list_messages(self, folder_id=None, query=None, page=0, limit=50, from_addr=None, to_addr=None, subject=None, begin=None, end=None):
        self._record('list_messages', folder_id, query, page, limit, from_addr=from_addr, to_addr=to_addr, subject=subject, begin=begin, end=end)
        return self.messages

    def get_message(self, message_id):
        self._record('get_message', message_id)
        return self.messages[0]

    def update_draft(self, message_id, message):
        self._record('update_draft', message_id, message)
        return {'ID': message_id, 'Metadata': {'ID': message_id}}

    def upload_attachment(self, filename, mime_type, key_packets_b64, data_packets, message_id=None, signature=None):
        self._record('upload_attachment', filename, mime_type, message_id, signature=signature)
        att_id = f'att-{len(self.calls)}'
        return {'ID': att_id, 'Name': filename, 'MIMEType': mime_type}

    def get_attachment_blob(self, attachment_id):
        self._record('get_attachment_blob', attachment_id)
        return self.attachment_blobs.get(attachment_id, b'')

    def mark_messages(self, message_ids, read=True):
        self._record('mark_messages', message_ids, read)

    def label_messages(self, message_ids, label_id):
        self._record('label_messages', message_ids, label_id)

    def unlabel_messages(self, message_ids, label_id):
        self._record('unlabel_messages', message_ids, label_id)

    def move_messages(self, message_ids, folder_id):
        self._record('move_messages', message_ids, folder_id)

    def delete_messages(self, message_ids):
        self._record('delete_messages', message_ids)

    def create_label(self, name, color, label_type=1, parent_id=None):
        self._record('create_label', name, color, label_type, parent_id)
        return {'ID': 'label-new', 'Name': name, 'Type': label_type, 'ParentID': parent_id or ''}

    def update_label(self, label_id, name, color):
        self._record('update_label', label_id, name, color)
        return {'ID': label_id, 'Name': name, 'Color': color}

    def delete_label(self, label_id):
        self._record('delete_label', label_id)

    def get_filters(self):
        self._record('get_filters')
        return self.filters

    def create_filter(self, name, sieve=None, tree=None, status=1, version=2):
        self._record('create_filter', name, sieve, tree, status, version)
        return {'ID': 'filter-new', 'Name': name}

    def delete_filter(self, filter_id):
        self._record('delete_filter', filter_id)

    def get_public_keys(self, email):
        self._record('get_public_keys', email)
        return {'Address': {'Keys': [{'PublicKey': test_public_key()}]}}

    def create_draft(self, message, parent_id=None, action=None):
        self._record('create_draft', message, parent_id=parent_id, action=action)
        return {'ID': 'draft-1', 'Metadata': {'ID': 'draft-1'}}

    def send_draft(self, message_id, packages):
        self._record('send_draft', message_id, packages)


@pytest.fixture
def service():
    settings = Settings(
        proton_username='user@example.com',
        proton_password='password',
        mailbox_password='mailbox',
        mcp_auth_token='1234567890abcdef',
    )
    client = FakeClient()
    crypto = MailCrypto([
        UnlockedAddress(
            id='addr-1',
            email=TEST_EMAIL,
            private_key=str(test_key()),
            passphrase=TEST_PASSPHRASE,
            public_key=test_public_key(),
        )
    ])
    return MailService(settings, client=client, crypto=crypto)


# --- Read path ---

# REQ-001
def test_message_view_maps_metadata_and_tags(service):
    view = service.list_messages()[0]
    assert view['id'] == 'msg-1'
    assert view['subject'] == 'Test subject'
    assert view['from']['Address'] == TEST_EMAIL
    assert view['tags'] == [{'id': 'label-1', 'name': 'Kategorie Eins'}]
    assert view['unread'] == 1
    assert 'body' not in view


# REQ-001
def test_message_view_includes_decrypted_body(service):
    view = service.get_message('msg-1')
    assert view['body'] == 'Encrypted body content'
    assert view['mime_type'] == 'text/plain'


# REQ-001
def test_message_view_reports_decryption_error(service):
    broken = full_message('msg-broken')
    broken['Body'] = '-----BEGIN PGP MESSAGE-----\nnot-valid\n'
    service.client.messages = [broken]
    view = service.get_message('msg-broken')
    assert view.get('decryption_error')
    assert view['body'] == ''


# REQ-003
def test_list_folders_builds_two_level_hierarchy(service):
    roots = service.list_folders()
    names = {item['name']: item for item in roots}
    assert 'Projekte' in names
    assert 'Arbeit' not in names  # nested, not a root
    children = names['Projekte']['children']
    assert [child['name'] for child in children] == ['Arbeit']
    assert children[0]['parent_id'] == 'folder-parent'
    assert 'Inbox' in names and 'Archive' in names  # system folders included


# REQ-004
def test_labels_cache_is_used_per_type(service):
    service.labels(1)
    service.labels(1)
    calls = [call for call in service.client.calls if call[0] == 'get_labels']
    assert len(calls) == 1


# REQ-002
def test_search_passes_query_through(service):
    service.search_messages('needle', folder_id='0', limit=7)
    call = next(call for call in service.client.calls if call[0] == 'list_messages')
    assert call[1] == ('0', 'needle', 0, 7)


# --- Write path ---

# REQ-020
def test_require_write_blocks_in_read_only():
    settings = Settings(
        proton_username='user@example.com',
        proton_password='password',
        mailbox_password='mailbox',
        mcp_auth_token='1234567890abcdef',
        mcp_read_only=True,
    )
    service_ro = MailService(settings, client=FakeClient())
    with pytest.raises(PermissionError, match='read-only'):
        service_ro.require_write()


# REQ-007
def test_send_email_builds_draft_and_package(service):
    result = service.send_email(
        from_address=TEST_EMAIL,
        to=[TEST_EMAIL],
        subject='Send test',
        body='Hello from tests',
    )
    assert result['sent'] is True
    calls = {name: args for name, args, _ in service.client.calls}
    draft = calls['create_draft'][0]
    assert draft['Subject'] == 'Send test'
    assert draft['Body'].startswith('-----BEGIN PGP MESSAGE-----')
    message_id, packages = calls['send_draft']
    assert message_id == 'draft-1'
    package = packages[0]
    assert package['Type'] == 1
    assert TEST_EMAIL in package['Addresses']
    assert package['Addresses'][TEST_EMAIL]['BodyKeyPacket']


# REQ-007
def test_send_email_rejects_wrong_from(service):
    with pytest.raises(ValueError, match='from_address'):
        service.send_email(from_address='other@example.com', to=[TEST_EMAIL], subject='x', body='y')


# REQ-008
def test_create_draft_returns_id_and_encrypts_body(service):
    result = service.create_draft(
        from_address=TEST_EMAIL,
        to=[TEST_EMAIL],
        subject='Draft test',
        body='Draft body content',
    )
    assert result['draft'] is True
    assert result['id'] == 'draft-1'
    calls = {name: args for name, args, _ in service.client.calls}
    draft = calls['create_draft'][0]
    assert draft['Subject'] == 'Draft test'
    assert draft['Body'].startswith('-----BEGIN PGP MESSAGE-----')
    assert draft['ToList'] == [{'Address': TEST_EMAIL, 'Name': ''}]
    assert 'send_draft' not in calls  # draft must not be sent


# REQ-008
def test_create_draft_rejects_wrong_from(service):
    with pytest.raises(ValueError, match='from_address'):
        service.create_draft(from_address='other@example.com', to=[TEST_EMAIL], subject='x', body='y')


# REQ-008
def test_create_draft_rejects_missing_recipients(service):
    with pytest.raises(ValueError, match='recipient'):
        service.create_draft(from_address=TEST_EMAIL, to=[], subject='x', body='y')


# --- Phase A: delete, star, extended search, folders ---

# REQ-017
def test_star_uses_starred_system_label(service):
    starred_id = service.star_messages(['m1'], star=True)
    assert starred_id == '10'
    calls = {name: args for name, args, _ in service.client.calls}
    assert calls['label_messages'] == (['m1'], '10')


# REQ-017
def test_unstar_unlabels(service):
    service.star_messages(['m1'], star=False)
    calls = {name: args for name, args, _ in service.client.calls}
    assert 'unlabel_messages' in calls


# REQ-002
def test_extended_search_passes_filters(service):
    service.search_messages(
        'needle', folder_id='0', limit=7,
        from_addr='a@example.com', to_addr='b@example.com',
        subject='Report', begin=1700000000, end=1700009999,
    )
    call = next(call for call in service.client.calls if call[0] == 'list_messages')
    assert call[2] == {
        'from_addr': 'a@example.com', 'to_addr': 'b@example.com',
        'subject': 'Report', 'begin': 1700000000, 'end': 1700009999,
    }


# REQ-018
def test_create_folder_uses_type3_and_default_color(service):
    result = service.create_folder('Neuer Ordner')
    call = next(call for call in service.client.calls if call[0] == 'create_label')
    assert call[1][2] == 3  # label_type folder
    assert call[1][1]  # color resolved from existing labels
    assert result['Name'] == 'Neuer Ordner'


# REQ-018
def test_create_folder_nested_under_parent(service):
    service.create_folder('Kind', parent_id='folder-parent')
    call = next(call for call in service.client.calls if call[0] == 'create_label')
    assert call[1][3] == 'folder-parent'


# REQ-018
def test_rename_and_delete_folder(service):
    service.rename_folder('folder-parent', 'Umbenannt')
    service.delete_folder('folder-child')
    calls = [call[0] for call in service.client.calls]
    assert 'update_label' in calls and 'delete_label' in calls


# REQ-018
def test_default_color_requires_existing_labels(service):
    service.client._labels = {}
    with pytest.raises(ValueError, match='color'):
        service.create_folder('X')


# --- Phase B: reply, forward, update draft, send draft ---

# REQ-019
def test_reply_builds_draft_linked_to_original(service):
    result = service.reply_message('msg-1', TEST_EMAIL, 'Here is my reply.')
    assert result['draft'] is True
    assert result['subject'].startswith('Re: ')
    assert result['in_reply_to'] == 'msg-1'
    create = next(call for call in service.client.calls if call[0] == 'create_draft')
    args, kwargs = create[1], create[2]
    assert kwargs.get('parent_id') == 'msg-1'
    assert kwargs.get('action') == 0
    assert args[0]['ToList'] == [{'Address': TEST_EMAIL, 'Name': ''}]
    assert 'send_draft' not in [call[0] for call in service.client.calls]


# REQ-019
def test_reply_all_includes_cc(service):
    original = full_message('msg-1')
    original['CCList'] = [{'Address': 'cc@example.com', 'Name': ''}]
    service.client.messages = [original]
    service.reply_message('msg-1', TEST_EMAIL, 'Reply to all.', reply_all=True)
    create = next(call for call in service.client.calls if call[0] == 'create_draft')
    assert create[2]['action'] == 1
    assert create[1][0]['CCList'] == [{'Address': 'cc@example.com', 'Name': ''}]


# REQ-019
def test_forward_builds_fwd_draft(service):
    result = service.forward_message('msg-1', TEST_EMAIL, ['other@example.com'], body='See this.')
    assert result['subject'].startswith('Fwd: ')
    create = next(call for call in service.client.calls if call[0] == 'create_draft')
    assert create[2]['action'] == 2
    assert create[1][0]['ToList'] == [{'Address': 'other@example.com', 'Name': ''}]


# REQ-008
def test_update_draft_edits_without_sending(service):
    result = service.update_draft('draft-1', TEST_EMAIL, [TEST_EMAIL], 'Updated subject', 'Updated body')
    assert result['id'] == 'draft-1'
    calls = [call[0] for call in service.client.calls]
    assert 'update_draft' in calls and 'send_draft' not in calls


# REQ-008
def test_send_draft_decrypts_and_sends(service):
    result = service.send_draft('msg-1')  # fixture message is a valid encrypted draft body
    assert result['sent'] is True
    calls = {name: args for name, args, _ in service.client.calls}
    message_id, packages = calls['send_draft']
    assert message_id == 'msg-1'
    assert packages[0]['Type'] == 1


# REQ-008
def test_send_draft_rejects_empty_recipients(service):
    empty = full_message('msg-empty')
    empty['ToList'] = []
    service.client.messages = [empty]
    with pytest.raises(ValueError, match='recipients'):
        service.send_draft('msg-empty')


# --- Phase C: attachments ---

# REQ-021
def test_attachment_encrypt_decrypt_roundtrip(service):
    content = b'PDF-like binary \x00\x01\x02 content'
    sender = service.crypto.addresses[0]
    key_packets, data_packet, session_key = service.crypto.encrypt_attachment(content, sender)
    assert session_key and key_packets and data_packet
    decrypted = service.crypto.decrypt_attachment(key_packets, data_packet)
    assert decrypted == content


# REQ-021
def test_attachment_signature_is_verifiable(service):
    from pgpy import PGPKey, PGPMessage, PGPSignature

    content = b'signed attachment content'
    sender = service.crypto.addresses[0]
    signature = service.crypto.sign_attachment(content, sender)
    assert isinstance(signature, bytes) and signature
    # verify: attach the detached signature to a fresh message of the same data
    message = PGPMessage.new(content)
    message |= PGPSignature.from_blob(signature)
    pubkey = PGPKey.from_blob(sender.public_key)
    pubkey = pubkey[0] if isinstance(pubkey, tuple) else pubkey
    pubkey.verify(message)  # raises PGPError if signature invalid


# REQ-021
def test_send_email_with_signing_includes_attachment_signature(service):
    import base64

    result = service.send_email(
        from_address=TEST_EMAIL,
        to=[TEST_EMAIL],
        subject='Signed with attachment',
        body='Signed body.',
        attachments=[{'name': 'report.txt', 'content_base64': base64.b64encode(b'x').decode('ascii')}],
    )
    assert result['signed'] is True
    call = next(call for call in service.client.calls if call[0] == 'upload_attachment')
    assert call[2]['signature']  # detached signature was uploaded (kwargs)


# REQ-021
def test_send_email_uploads_attachments_and_includes_keys(service):
    import base64

    content = b'attachment content'
    result = service.send_email(
        from_address=TEST_EMAIL,
        to=[TEST_EMAIL],
        subject='With attachment',
        body='See attachment.',
        attachments=[{'name': 'report.txt', 'content_base64': base64.b64encode(content).decode('ascii')}],
    )
    assert result['sent'] is True
    assert result['attachments'] == ['report.txt']
    calls = {name: args for name, args, _ in service.client.calls}
    assert calls['upload_attachment'][0] == 'report.txt'
    assert calls['upload_attachment'][2] == 'draft-1'  # uploaded with draft message id
    draft = calls['create_draft'][0]
    assert draft['Attachments'][0]['Name'] == 'report.txt'
    assert draft['Attachments'][0]['KeyPackets']
    message_id, packages = calls['send_draft']
    package = packages[0]
    assert package['MIMEType'] == 'text/plain'  # CHANGED: attachments stay unsigned, plain package
    att_id = package['Addresses'][TEST_EMAIL]['AttachmentKeyPackets']
    assert att_id  # server-assigned attachment id used


# REQ-021
def test_send_email_rejects_invalid_attachment_base64(service):
    with pytest.raises(ValueError, match='base64'):
        service.send_email(
            from_address=TEST_EMAIL, to=[TEST_EMAIL], subject='x', body='y',
            attachments=[{'name': 'a.txt', 'content_base64': '!!!not-base64!!!'}],
        )


# REQ-008
def test_send_draft_rejects_attachments(service):
    with_att = full_message('msg-att')
    with_att['Attachments'] = [{'ID': 'att-1', 'Name': 'f.txt', 'KeyPackets': 'abc'}]
    service.client.messages = [with_att]
    with pytest.raises(ValueError, match='attachments'):
        service.send_draft('msg-att')


# REQ-006
def test_get_attachment_returns_base64_content(service):
    content = b'file bytes here'
    sender = service.crypto.addresses[0]
    key_packets, data_packet, _ = service.crypto.encrypt_attachment(content, sender)
    service.client.messages = [{
        **full_message('msg-2'),
        'Attachments': [{'ID': 'att-9', 'Name': 'file.bin', 'MIMEType': 'application/octet-stream', 'KeyPackets': key_packets}],
    }]
    service.client.attachment_blobs['att-9'] = data_packet
    result = service.get_attachment('msg-2', 'att-9')
    assert result['name'] == 'file.bin'
    assert __import__('base64').b64decode(result['content_base64']) == content


# REQ-006
def test_list_attachments_maps_metadata(service):
    service.client.messages = [{
        **full_message('msg-3'),
        'Attachments': [{'ID': 'att-1', 'Name': 'doc.pdf', 'Size': 42, 'MIMEType': 'application/pdf', 'KeyPackets': 'x'}],
    }]
    result = service.list_attachments('msg-3')
    assert result == [{'id': 'att-1', 'name': 'doc.pdf', 'size': 42, 'mime_type': 'application/pdf'}]


# REQ-020
async def test_tool_create_draft_registered_and_write_gated(service):
    from fastmcp import FastMCP

    from proton_mail_mcp.tools import WRITE_TOOL_NAMES, register_tools

    assert 'mail_create_draft' in WRITE_TOOL_NAMES
    mcp = FastMCP('test')
    register_tools(mcp, service)
    await mcp.call_tool(
        'mail_create_draft',
        {'from_address': TEST_EMAIL, 'to': [TEST_EMAIL], 'subject': 'x', 'body': 'y'},
    )
    calls = [call[0] for call in service.client.calls]
    assert 'create_draft' in calls and 'send_draft' not in calls


# REQ-007
def test_send_email_rejects_missing_recipients(service):
    with pytest.raises(ValueError, match='recipient'):
        service.send_email(from_address=TEST_EMAIL, to=[], subject='x', body='y')


# REQ-007
def test_send_email_rejects_bad_body_format(service):
    with pytest.raises(ValueError, match='body_format'):
        service.send_email(
            from_address=TEST_EMAIL, to=[TEST_EMAIL], subject='x', body='y', body_format='rtf'
        )


# REQ-007
def test_send_email_requires_public_key_without_cleartext(service):
    service.client.get_public_keys = lambda email: {'Address': {'Keys': []}}
    with pytest.raises(ValueError, match='public key'):
        service.send_email(from_address=TEST_EMAIL, to=['unknown@example.com'], subject='x', body='y')


# --- Tool handlers ---

# REQ-014 / REQ-015
async def test_tool_archive_and_spam_use_system_folder_ids(service):
    from fastmcp import FastMCP

    from proton_mail_mcp.tools import register_tools

    mcp = FastMCP('test')
    register_tools(mcp, service)
    await mcp.call_tool('mail_archive', {'message_ids': ['m1']})
    await mcp.call_tool('mail_spam', {'message_ids': ['m2']})
    moves = [call for call in service.client.calls if call[0] == 'move_messages']
    assert moves[0][1] == (['m1'], '6')
    assert moves[1][1] == (['m2'], '4')


# REQ-011
async def test_tool_tag_and_untag(service):
    from fastmcp import FastMCP

    from proton_mail_mcp.tools import register_tools

    mcp = FastMCP('test')
    register_tools(mcp, service)
    await mcp.call_tool('mail_tag', {'message_ids': ['m1'], 'tag_ids': ['label-2']})
    await mcp.call_tool('mail_tag', {'message_ids': ['m1'], 'tag_ids': ['label-2'], 'remove': True})
    calls = [call[0] for call in service.client.calls]
    assert 'label_messages' in calls and 'unlabel_messages' in calls


# REQ-013
async def test_tool_filter_crud(service):
    from fastmcp import FastMCP

    from proton_mail_mcp.tools import register_tools

    mcp = FastMCP('test')
    register_tools(mcp, service)
    await mcp.call_tool('mail_create_filter', {'name': 'f1', 'sieve': 'require ["fileinto"];'})
    await mcp.call_tool('mail_delete_filter', {'filter_id': 'filter-1'})
    with pytest.raises(Exception, match='sieve or tree'):
        await mcp.call_tool('mail_create_filter', {'name': 'f2'})


# REQ-020
async def test_tool_write_blocked_in_read_only():
    from fastmcp import FastMCP

    from proton_mail_mcp.tools import register_tools

    settings = Settings(
        proton_username='user@example.com',
        proton_password='password',
        mailbox_password='mailbox',
        mcp_auth_token='1234567890abcdef',
        mcp_read_only=True,
    )
    service_ro = MailService(settings, client=FakeClient())
    mcp = FastMCP('test')
    register_tools(mcp, service_ro, read_only=True)
    with pytest.raises(Exception, match='read-only|Unknown tool'):
        await mcp.call_tool('mail_send', {'from_address': TEST_EMAIL, 'to': [TEST_EMAIL], 'subject': 'x', 'body': 'y'})


# REQ-009
async def test_tool_mark_read_and_unread(service):
    from fastmcp import FastMCP

    from proton_mail_mcp.tools import register_tools

    mcp = FastMCP('test')
    register_tools(mcp, service)
    await mcp.call_tool('mail_mark_read', {'message_ids': ['m1']})
    await mcp.call_tool('mail_mark_read', {'message_ids': ['m2'], 'read': False})
    marks = [call for call in service.client.calls if call[0] == 'mark_messages']
    assert marks[0][1] == (['m1'], True)
    assert marks[1][1] == (['m2'], False)


# REQ-016
async def test_tool_delete_messages(service):
    from fastmcp import FastMCP

    from proton_mail_mcp.tools import register_tools

    mcp = FastMCP('test')
    register_tools(mcp, service)
    await mcp.call_tool('mail_delete', {'message_ids': ['m1', 'm2']})
    assert ('delete_messages', (['m1', 'm2'],), {}) in service.client.calls


# REQ-012
async def test_tool_tag_create_and_delete(service):
    from fastmcp import FastMCP

    from proton_mail_mcp.tools import register_tools

    mcp = FastMCP('test')
    register_tools(mcp, service)
    await mcp.call_tool('mail_create_tag', {'name': 'projekt-x', 'color': '#ff0000'})
    await mcp.call_tool('mail_delete_tag', {'tag_id': 'label-new'})
    creates = [call for call in service.client.calls if call[0] == 'create_label']
    assert creates[0][1] == ('projekt-x', '#ff0000', 1, None)
    assert ('delete_label', ('label-new',), {}) in service.client.calls
