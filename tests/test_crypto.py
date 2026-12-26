"""Crypto round-trip tests using PGPym."""

import base64

import pytest
from pgpy import PGPKey, PGPUID, PGPMessage
from pgpy.constants import (
    CompressionAlgorithm,
    HashAlgorithm,
    KeyFlags,
    PubKeyAlgorithm,
    SymmetricKeyAlgorithm,
)

from proton_mail_mcp.proton.crypto import MailCrypto
from proton_mail_mcp.proton.models import RecipientPreference, UnlockedAddress


@pytest.fixture(scope='module')
# REQ-025
def test_key():
    key = PGPKey.new(PubKeyAlgorithm.RSAEncryptOrSign, 2048)
    uid = PGPUID.new('Test User', email='test@example.com')
    key.add_uid(
        uid,
        usage={KeyFlags.Sign, KeyFlags.EncryptCommunications, KeyFlags.EncryptStorage},
        hashes=[HashAlgorithm.SHA256],
        ciphers=[SymmetricKeyAlgorithm.AES256],
        compression=[CompressionAlgorithm.ZLIB],
    )
    key.protect('test-only', SymmetricKeyAlgorithm.AES256, HashAlgorithm.SHA256)
    return key


# REQ-025
def test_draft_and_package_roundtrip(test_key):
    private_key = str(test_key)
    public_key = str(test_key.pubkey)
    address = UnlockedAddress(
        id='addr-1',
        email='test@example.com',
        private_key=private_key,
        passphrase='test-only',
        public_key=public_key,
    )
    crypto = MailCrypto([address])

    draft = crypto.encrypt_draft('draft body', address)
    assert draft.startswith('-----BEGIN PGP MESSAGE-----')
    with test_key.unlock('test-only'):
        assert key_decrypt(test_key, draft) == 'draft body'

    package = crypto.build_package(
        'package body',
        'text/plain',
        address,
        [RecipientPreference('test@example.com', [public_key], False)],
    )
    assert package['Type'] == 1
    assert package['Addresses']['test@example.com']['Type'] == 1

    key_packet = base64.b64decode(package['Addresses']['test@example.com']['BodyKeyPacket'])
    data_packet = base64.b64decode(package['Body'])
    with test_key.unlock('test-only'):
        assert key_decrypt(test_key, key_packet + data_packet) == 'package body'


# REQ-025
def test_build_package_signature_roundtrip(test_key):
    private_key = str(test_key)
    public_key = str(test_key.pubkey)
    address = UnlockedAddress(
        id='addr-1',
        email='test@example.com',
        private_key=private_key,
        passphrase='test-only',
        public_key=public_key,
    )
    crypto = MailCrypto([address])

    package = crypto.build_package(
        'signed body',
        'text/plain',
        address,
        [RecipientPreference('test@example.com', [public_key], False)],
        sign=True,
    )
    assert package['Addresses']['test@example.com']['Signature'] == 1

    key_packet = base64.b64decode(package['Addresses']['test@example.com']['BodyKeyPacket'])
    data_packet = base64.b64decode(package['Body'])
    with test_key.unlock('test-only'):
        decrypted = test_key.decrypt(PGPMessage.from_blob(key_packet + data_packet))
    assert decrypted.message == 'signed body'
    assert decrypted.signatures  # signature is embedded in the encrypted data


# REQ-025
def test_build_package_unsigned_has_signature_field_zero(test_key):
    private_key = str(test_key)
    public_key = str(test_key.pubkey)
    address = UnlockedAddress(
        id='addr-1',
        email='test@example.com',
        private_key=private_key,
        passphrase='test-only',
        public_key=public_key,
    )
    crypto = MailCrypto([address])
    package = crypto.build_package(
        'body', 'text/plain', address,
        [RecipientPreference('test@example.com', [public_key], False)],
        sign=False,
    )
    assert package['Addresses']['test@example.com']['Signature'] == 0


def key_decrypt(key: PGPKey, data: str | bytes) -> str:
    message = PGPMessage.from_blob(data)
    if isinstance(message, tuple):
        message = message[0]
    with key.unlock('test-only'):
        return key.decrypt(message).message
