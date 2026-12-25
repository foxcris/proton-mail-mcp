"""OpenPGP operations for Proton Mail using PGPym."""

from __future__ import annotations

import base64
import secrets
from email import policy
from email.parser import BytesParser

import pgpy
from pgpy import PGPKey, PGPMessage
from pgpy.constants import SymmetricKeyAlgorithm

from .models import RecipientPreference, UnlockedAddress


class CryptoError(Exception):
    """A cryptographic operation failed without exposing key material."""


def _load_key(blob: str | bytes) -> PGPKey:
    loaded = PGPKey.from_blob(blob)
    return loaded[0] if isinstance(loaded, tuple) and loaded else loaded


def _load_message(blob: str | bytes) -> PGPMessage:
    loaded = PGPMessage.from_blob(blob)
    return loaded[0] if isinstance(loaded, tuple) and loaded else loaded


def _decrypt_with_key(armored: str, key_blob: str, passphrase: str) -> bytes:
    key = _load_key(key_blob)
    try:
        message = _load_message(armored)  # CHANGED: parse inside try so malformed armor becomes CryptoError
        if passphrase:
            with key.unlock(passphrase):
                decrypted = key.decrypt(message)
        else:
            decrypted = key.decrypt(message)
    except Exception as error:
        raise CryptoError('OpenPGP decryption failed') from error
    value = decrypted.message
    if isinstance(value, str):
        return value.encode('utf-8')
    if isinstance(value, bytearray):
        return bytes(value)
    if not isinstance(value, bytes):
        raise CryptoError('OpenPGP decryption returned an unsupported type')
    return value


def _packet_header_len(message: bytes) -> int:
    if not message or message[0] & 0x80 == 0:
        raise CryptoError('invalid OpenPGP packet header')
    first = message[0]
    if first & 0x40:
        length = message[1]
        if length < 192:
            return 2 + length
        if length < 224:
            return 3 + ((length - 192) << 8) + message[2] + 192
        if length == 255:
            return 6 + int.from_bytes(message[2:6], 'big')
        raise CryptoError('partial OpenPGP packet length is unsupported')
    length_type = first & 0x03
    if length_type == 0:
        return 2 + message[1]
    if length_type == 1:
        return 3 + int.from_bytes(message[1:3], 'big')
    if length_type == 2:
        return 5 + int.from_bytes(message[1:5], 'big')
    raise CryptoError('indeterminate OpenPGP packet length is unsupported')


def split_key_and_data_packets(message: bytes) -> tuple[bytes, bytes]:
    """Split one PKESK packet from the following encrypted data packet."""
    if not message:
        raise CryptoError('empty OpenPGP message')
    first = message[0]
    tag = (first & 0x3F) if first & 0x40 else ((first >> 2) & 0x0F)
    if tag != 1:
        raise CryptoError('first OpenPGP packet is not PKESK')
    split = _packet_header_len(message)
    if split >= len(message):
        raise CryptoError('OpenPGP data packet is missing')
    second = message[split]
    second_tag = (second & 0x3F) if second & 0x40 else ((second >> 2) & 0x0F)
    if second_tag != 18:
        raise CryptoError('OpenPGP data packet is not SEIPD')
    return message[:split], message[split:]


def _first_fingerprint(key_blob: str) -> str:
    key = _load_key(key_blob)
    return str(key.fingerprint)


class MailCrypto:
    """Encrypt, decrypt and package mail bodies for Proton's API."""

    def __init__(self, addresses: list[UnlockedAddress]):
        self.addresses = addresses

    def decrypt_body(self, armored_body: str, mime_type: str = '') -> tuple[str, str]:
        if not armored_body.startswith('-----BEGIN PGP MESSAGE-----'):
            return armored_body, mime_type or 'text/plain'
        errors = 0
        for address in self.addresses:
            try:
                decrypted = _decrypt_with_key(
                    armored_body, address.private_key, address.passphrase
                )
            except CryptoError:
                errors += 1
                continue
            return self._parse_decrypted(decrypted, mime_type)
        if errors == len(self.addresses):
            raise CryptoError('message body could not be decrypted with unlocked address keys')
        raise CryptoError('no address keys available')

    @staticmethod
    def _parse_decrypted(data: bytes, mime_type: str) -> tuple[str, str]:
        if mime_type.startswith('multipart/') or b'Content-Type:' in data[:4096]:
            message = BytesParser(policy=policy.default).parsebytes(data)
            html = ''
            text = ''
            for part in message.walk():
                content_type = part.get_content_type()
                if content_type == 'text/html':
                    html = part.get_content()
                elif content_type == 'text/plain' and not text:
                    text = part.get_content()
            if html:
                return html, 'text/html'
            if text:
                return text, 'text/plain'
        return data.decode('utf-8', errors='replace'), mime_type or 'text/plain'

    def encrypt_draft(self, body: str, sender: UnlockedAddress) -> str:
        try:
            key = _load_key(sender.private_key)
            encrypted = key.pubkey.encrypt(
                PGPMessage.new(body),
                cipher=SymmetricKeyAlgorithm.AES256,
            )
        except Exception as error:
            raise CryptoError('draft encryption failed') from error
        return str(encrypted)

    def sign_attachment(self, data: bytes, sender: UnlockedAddress) -> bytes:
        """Create a detached signature over the raw attachment data, binary packets.

        Reference: Proton WebClients attachmentUploader.ts sends it as the
        multipart field 'Signature' (binary, like CryptoProxy format='binary').
        """
        try:
            key = _load_key(sender.private_key)
            message = PGPMessage.new(data)
            if sender.passphrase:
                with key.unlock(sender.passphrase):
                    signature = key.sign(message)
            else:
                signature = key.sign(message)
        except Exception as error:
            raise CryptoError('attachment signing failed') from error
        return bytes(signature)

    def encrypt_attachment(self, data: bytes, sender: UnlockedAddress) -> tuple[str, bytes, bytes]:
        """Encrypt one attachment: returns (key_packets_b64, data_packet_bytes, session_key)."""
        if not data:
            raise CryptoError('empty attachment data')
        session_key = SymmetricKeyAlgorithm.AES256.gen_key()
        if not isinstance(session_key, bytes):
            session_key = bytes(session_key)
        try:
            key = _load_key(sender.public_key)
            encrypted = key.encrypt(
                PGPMessage.new(data), sessionkey=session_key, cipher=SymmetricKeyAlgorithm.AES256
            )
            key_packet, data_packet = split_key_and_data_packets(bytes(encrypted))
        except CryptoError:
            raise
        except Exception as error:
            raise CryptoError('attachment encryption failed') from error
        return (
            base64.b64encode(key_packet).decode('ascii'),
            data_packet,
            session_key,
        )

    def decrypt_attachment(self, key_packets_b64: str, data: bytes) -> bytes:
        """Decrypt attachment key packets plus blob data back to raw file bytes."""
        if not key_packets_b64 or not data:
            raise CryptoError('attachment is missing key packets or data')
        try:
            combined = base64.b64decode(key_packets_b64) + data
        except Exception as error:
            raise CryptoError('attachment key packets are not valid base64') from error
        errors = 0
        for address in self.addresses:
            key = _load_key(address.private_key)
            try:
                message = _load_message(combined)
                if address.passphrase:
                    with key.unlock(address.passphrase):
                        decrypted = key.decrypt(message)
                else:
                    decrypted = key.decrypt(message)
            except Exception:
                errors += 1
                continue
            value = decrypted.message
            if isinstance(value, str):
                return value.encode('utf-8')
            if isinstance(value, bytearray):
                return bytes(value)
            if isinstance(value, bytes):
                return value
            raise CryptoError('attachment decryption returned an unsupported type')
        if errors == len(self.addresses):
            raise CryptoError('attachment could not be decrypted with unlocked address keys')
        raise CryptoError('no address keys available')

    def build_package(
        self,
        body: str,
        mime_type: str,
        sender: UnlockedAddress,
        recipients: list[RecipientPreference],
        attachment_keys: dict[str, bytes] | None = None,
        sign: bool = False,
    ) -> dict:
        """Build one encrypted Proton package with per-recipient key packets."""
        session_key = SymmetricKeyAlgorithm.AES256.gen_key()
        if not isinstance(session_key, bytes):
            session_key = bytes(session_key)
        encrypted_recipients = [recipient for recipient in recipients if recipient.public_keys]
        if not encrypted_recipients:
            raise CryptoError('no recipient public key available')

        # CHANGED: sign-then-encrypt like the official clients (signature lives
        # inside the encrypted data packet; recipients verify with the sender key)
        plaintext = PGPMessage.new(body)
        if sign:
            try:
                sender_key = _load_key(sender.private_key)
                if sender.passphrase:
                    with sender_key.unlock(sender.passphrase):
                        plaintext |= sender_key.sign(plaintext)
                else:
                    plaintext |= sender_key.sign(plaintext)
            except Exception as error:
                raise CryptoError('message signing failed') from error

        anchor = encrypted_recipients[0]
        try:
            anchor_key = _load_key(anchor.public_keys[0])
            encrypted = anchor_key.encrypt(
                plaintext, sessionkey=session_key, cipher=SymmetricKeyAlgorithm.AES256
            )
            key_packet, data_packet = split_key_and_data_packets(bytes(encrypted))
        except Exception as error:
            raise CryptoError('message package encryption failed') from error

        package = {
            'Addresses': {},
            'MIMEType': mime_type,
            'Type': 0,
            'Body': base64.b64encode(data_packet).decode('ascii'),
            'BodyKeyPacket': base64.b64encode(key_packet).decode('ascii'),
        }
        package['Addresses'][anchor.email] = {
            'Type': 1,
            'BodyKeyPacket': base64.b64encode(key_packet).decode('ascii'),
            'Signature': 1 if sign else 0,  # CHANGED: always present like the official clients
        }
        package['Type'] |= 1

        for recipient in encrypted_recipients[1:]:
            try:
                key = _load_key(recipient.public_keys[0])
                key_only = key.encrypt(
                    PGPMessage.new(''), sessionkey=session_key, cipher=SymmetricKeyAlgorithm.AES256
                )
                recipient_key_packet, _ = split_key_and_data_packets(bytes(key_only))
            except Exception as error:
                raise CryptoError(f'key packet encryption failed for {recipient.email}') from error
            package['Addresses'][recipient.email] = {
                'Type': 1,
                'BodyKeyPacket': base64.b64encode(recipient_key_packet).decode('ascii'),
                'Signature': 1 if sign else 0,  # CHANGED: always present like the official clients
            }
            package['Type'] |= 1

        # CHANGED: per-recipient attachment key packets for the encrypt-to-all scheme
        attachment_keys = attachment_keys or {}
        for recipient in encrypted_recipients:
            if not attachment_keys:
                break
            recipient_entry = package['Addresses'].get(recipient.email)
            if recipient_entry is None:
                continue
            att_packets: dict[str, str] = {}
            for att_id, att_session_key in attachment_keys.items():
                try:
                    key = _load_key(recipient.public_keys[0])
                    key_only = key.encrypt(
                        PGPMessage.new(''), sessionkey=att_session_key, cipher=SymmetricKeyAlgorithm.AES256
                    )
                    att_key_packet, _ = split_key_and_data_packets(bytes(key_only))
                except Exception as error:
                    raise CryptoError(f'attachment key packet encryption failed for {recipient.email}') from error
                att_packets[att_id] = base64.b64encode(att_key_packet).decode('ascii')
            recipient_entry['AttachmentKeyPackets'] = att_packets

        for recipient in recipients:
            if recipient.public_keys:
                continue
            if not recipient.allow_cleartext:
                raise CryptoError(f'no public key available for recipient {recipient.email}')
            package['Addresses'][recipient.email] = {'Type': 4}
            package['Type'] |= 4
            package['BodyKey'] = {
                'Key': base64.b64encode(session_key).decode('ascii'),
                'Algorithm': 'aes256',
            }
            if attachment_keys:
                # CHANGED: cleartext recipients receive attachment session keys openly
                package['AttachmentKeys'] = {
                    att_id: {
                        'Key': base64.b64encode(att_key).decode('ascii'),
                        'Algorithm': 'aes256',
                    }
                    for att_id, att_key in attachment_keys.items()
                }
        return package
