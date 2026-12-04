"""Encryption for secrets we store, such as Discord webhook tokens.

A webhook token lets anyone post into the channel as any name, so it's kept
encrypted at rest with a key derived from SECRET_KEY. If SECRET_KEY changes
the old tokens can't be read; callers treat that as "no webhook" and make a
new one.
"""

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings


def _fernet():
    digest = hashlib.sha256(
        f"cardboard-chat-secrets:{settings.SECRET_KEY}".encode()
    ).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt(value):
    if not value:
        return ""
    return _fernet().encrypt(value.encode()).decode()


def decrypt(value):
    """The plain text, or None if it's missing or can't be decrypted."""
    if not value:
        return None
    try:
        return _fernet().decrypt(value.encode()).decode()
    except (InvalidToken, ValueError):
        return None
