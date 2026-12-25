"""Synthetic Proton API test data mirroring real API shapes.

Covers the live test account layout: two label categories, two nested
folder levels, and one message assigned to each.
"""

from __future__ import annotations

import threading

from pgpy import PGPKey, PGPUID, PGPMessage
from pgpy.constants import (
    CompressionAlgorithm,
    HashAlgorithm,
    KeyFlags,
    PubKeyAlgorithm,
    SymmetricKeyAlgorithm,
)

TEST_EMAIL = 'sender@example.com'
TEST_PASSPHRASE = 'test-only-passphrase'

_KEY_LOCK = threading.Lock()
_KEY_CACHE: dict[str, PGPKey] = {}


def test_key() -> PGPKey:
    """Create (once) a password-protected RSA test key."""
    with _KEY_LOCK:
        if 'key' not in _KEY_CACHE:
            key = PGPKey.new(PubKeyAlgorithm.RSAEncryptOrSign, 2048)
            uid = PGPUID.new('Test User', email=TEST_EMAIL)
            key.add_uid(
                uid,
                usage={
                    KeyFlags.Sign,
                    KeyFlags.EncryptCommunications,
                    KeyFlags.EncryptStorage,
                },
                hashes=[HashAlgorithm.SHA256],
                ciphers=[SymmetricKeyAlgorithm.AES256],
                compression=[CompressionAlgorithm.ZLIB],
            )
            key.protect(TEST_PASSPHRASE, SymmetricKeyAlgorithm.AES256, HashAlgorithm.SHA256)
            _KEY_CACHE['key'] = key
        return _KEY_CACHE['key']


def test_public_key() -> str:
    return str(test_key().pubkey)


def encrypt_body(plaintext: str) -> str:
    """Encrypt a plaintext body to the test key, armored like Proton bodies."""
    key = test_key()
    message = key.pubkey.encrypt(PGPMessage.new(plaintext))
    return str(message)


# --- Labels and folders (mirror of the live test account layout) ---

def system_folders() -> list[dict]:
    """Type 4 system folders as returned by core/v4/labels."""
    return [
        {'ID': '0', 'Name': 'Inbox', 'Type': 4, 'ParentID': '', 'Path': '', 'Order': 1},
        {'ID': '3', 'Name': 'Trash', 'Type': 4, 'ParentID': '', 'Path': '', 'Order': 2},
        {'ID': '4', 'Name': 'Spam', 'Type': 4, 'ParentID': '', 'Path': '', 'Order': 3},
        {'ID': '6', 'Name': 'Archive', 'Type': 4, 'ParentID': '', 'Path': '', 'Order': 4},
        {'ID': '10', 'Name': 'Starred', 'Type': 4, 'ParentID': '', 'Path': '', 'Order': 5},
        {'ID': '11', 'Name': 'Sent', 'Type': 4, 'ParentID': '', 'Path': '', 'Order': 6},
    ]


def nested_folders() -> list[dict]:
    """Type 3 user folders with two levels: parent 'Projekte' > child 'Arbeit'."""
    return [
        {'ID': 'folder-parent', 'Name': 'Projekte', 'Type': 3, 'ParentID': '', 'Path': '', 'Order': 1},
        {'ID': 'folder-child', 'Name': 'Arbeit', 'Type': 3, 'ParentID': 'folder-parent', 'Path': '/Projekte', 'Order': 2},
    ]


def user_labels() -> list[dict]:
    """Type 1 user labels: the two test categories."""
    return [
        {'ID': 'label-1', 'Name': 'Kategorie Eins', 'Type': 1, 'Color': '#7c3aed', 'ParentID': '', 'Path': '', 'Order': 1},
        {'ID': 'label-2', 'Name': 'Kategorie Zwei', 'Type': 1, 'Color': '#0ea5e9', 'ParentID': '', 'Path': '', 'Order': 2},
    ]


def sample_filters() -> list[dict]:
    return [
        {
            'ID': 'filter-1',
            'Name': 'Test filter',
            'Status': 1,
            'Version': 2,
            'Sieve': 'require ["fileinto"];',
        },
    ]


# --- Messages ---

def message_list_item(
    message_id: str = 'msg-1',
    subject: str = 'Test subject',
    label_ids: list[str] | None = None,
    unread: int = 1,
) -> dict:
    """Shape of one entry in GET mail/v4/messages responses."""
    return {
        'ID': message_id,
        'Subject': subject,
        'Unread': unread,
        'Sender': {'Address': TEST_EMAIL, 'Name': 'Test Sender'},
        'ToList': [{'Address': 'recipient@example.com', 'Name': ''}],
        'CCList': [],
        'BCCList': [],
        'LabelIDs': label_ids or [],
        'Time': 1700000000,
        'Size': 1024,
        'NumAttachments': 0,
        'IsEncrypted': 1,
    }


def full_message(
    message_id: str = 'msg-1',
    subject: str = 'Test subject',
    label_ids: list[str] | None = None,
    plaintext: str = 'Encrypted body content',
    unread: int = 1,
) -> dict:
    """Shape of GET mail/v4/messages/{id}: Body is an armored PGP string."""
    message = message_list_item(message_id, subject, label_ids, unread)
    message['Body'] = encrypt_body(plaintext)
    message['MIMEType'] = 'text/plain'
    return message
