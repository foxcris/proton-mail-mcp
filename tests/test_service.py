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
    message_list_item,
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

    def _record(self, name, *args, **kwargs):
        self.calls.append((name, args, kwargs))

    def get_labels(self, label_type):
        self._record('get_labels', label_type)
        return self._labels.get(label_type, [])

    def list_messages(self, folder_id=None, query=None, page=0, limit=50):
        self._record('list_messages', folder_id, query, page, limit)
        return self.messages

    def get_message(self, message_id):
        self._record('get_message', message_id)
        return self.messages[0]

    def mark_messages(self, message_ids, read=True):
        self._record('mark_messages', message_ids, read)

    def label_messages(self, message_ids, label_id):
        self._record('label_messages', message_ids, label_id)

    def unlabel_messages(self, message_ids, label_id):
        self._record('unlabel_messages', message_ids, label_id)

    def move_messages(self, message_ids, folder_id):
        self._record('move_messages', message_ids, folder_id)

    def create_label(self, name, color, label_type=1):
        self._record('create_label', name, color, label_type)
        return {'ID': 'label-new', 'Name': name, 'Type': label_type}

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

    def create_draft(self, message):
        self._record('create_draft', message)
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

def test_message_view_maps_metadata_and_tags(service):
    view = service.list_messages()[0]
    assert view['id'] == 'msg-1'
    assert view['subject'] == 'Test subject'
    assert view['from']['Address'] == TEST_EMAIL
    assert view['tags'] == [{'id': 'label-1', 'name': 'Kategorie Eins'}]
    assert view['unread'] == 1
    assert 'body' not in view


def test_message_view_includes_decrypted_body(service):
    view = service.get_message('msg-1')
    assert view['body'] == 'Encrypted body content'
    assert view['mime_type'] == 'text/plain'


def test_message_view_reports_decryption_error(service):
    broken = full_message('msg-broken')
    broken['Body'] = '-----BEGIN PGP MESSAGE-----\nnot-valid\n'
    service.client.messages = [broken]
    view = service.get_message('msg-broken')
    assert view.get('decryption_error')
    assert view['body'] == ''


def test_list_folders_builds_two_level_hierarchy(service):
    roots = service.list_folders()
    names = {item['name']: item for item in roots}
    assert 'Projekte' in names
    assert 'Arbeit' not in names  # nested, not a root
    children = names['Projekte']['children']
    assert [child['name'] for child in children] == ['Arbeit']
    assert children[0]['parent_id'] == 'folder-parent'
    assert 'Inbox' in names and 'Archive' in names  # system folders included


def test_labels_cache_is_used_per_type(service):
    service.labels(1)
    service.labels(1)
    calls = [call for call in service.client.calls if call[0] == 'get_labels']
    assert len(calls) == 1


def test_search_passes_query_through(service):
    service.search_messages('needle', folder_id='0', limit=7)
    call = next(call for call in service.client.calls if call[0] == 'list_messages')
    assert call[1] == ('0', 'needle', 0, 7)


# --- Write path ---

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


def test_send_email_rejects_wrong_from(service):
    with pytest.raises(ValueError, match='from_address'):
        service.send_email(from_address='other@example.com', to=[TEST_EMAIL], subject='x', body='y')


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


def test_create_draft_rejects_wrong_from(service):
    with pytest.raises(ValueError, match='from_address'):
        service.create_draft(from_address='other@example.com', to=[TEST_EMAIL], subject='x', body='y')


def test_create_draft_rejects_missing_recipients(service):
    with pytest.raises(ValueError, match='recipient'):
        service.create_draft(from_address=TEST_EMAIL, to=[], subject='x', body='y')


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


def test_send_email_rejects_missing_recipients(service):
    with pytest.raises(ValueError, match='recipient'):
        service.send_email(from_address=TEST_EMAIL, to=[], subject='x', body='y')


def test_send_email_rejects_bad_body_format(service):
    with pytest.raises(ValueError, match='body_format'):
        service.send_email(
            from_address=TEST_EMAIL, to=[TEST_EMAIL], subject='x', body='y', body_format='rtf'
        )


def test_send_email_requires_public_key_without_cleartext(service):
    service.client.get_public_keys = lambda email: {'Address': {'Keys': []}}
    with pytest.raises(ValueError, match='public key'):
        service.send_email(from_address=TEST_EMAIL, to=['unknown@example.com'], subject='x', body='y')


# --- Tool handlers ---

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


async def test_tool_tag_and_untag(service):
    from fastmcp import FastMCP

    from proton_mail_mcp.tools import register_tools

    mcp = FastMCP('test')
    register_tools(mcp, service)
    await mcp.call_tool('mail_tag', {'message_ids': ['m1'], 'tag_ids': ['label-2']})
    await mcp.call_tool('mail_tag', {'message_ids': ['m1'], 'tag_ids': ['label-2'], 'remove': True})
    calls = [call[0] for call in service.client.calls]
    assert 'label_messages' in calls and 'unlabel_messages' in calls


async def test_tool_filter_crud(service):
    from fastmcp import FastMCP

    from proton_mail_mcp.tools import register_tools

    mcp = FastMCP('test')
    register_tools(mcp, service)
    await mcp.call_tool('mail_create_filter', {'name': 'f1', 'sieve': 'require ["fileinto"];'})
    await mcp.call_tool('mail_delete_filter', {'filter_id': 'filter-1'})
    with pytest.raises(Exception, match='sieve or tree'):
        await mcp.call_tool('mail_create_filter', {'name': 'f2'})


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
