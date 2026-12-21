"""Token hashing and encryption of stored Seerr sessions."""

import base64
import hashlib
import secrets

from cryptography.fernet import Fernet, InvalidToken

from app.config import get_settings


def new_token() -> str:
    """256 bits of randomness, url-safe."""
    return secrets.token_urlsafe(32)


def hash_token(raw: str) -> str:
    """Tokens are random, so a plain SHA-256 is enough (nothing to brute-force)."""
    return hashlib.sha256(raw.encode()).hexdigest()


def _fernet() -> Fernet:
    key = hashlib.sha256(("scopeo-seerr-session:" + get_settings().secret_key).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt(text: str) -> str:
    return _fernet().encrypt(text.encode()).decode()


def decrypt(blob: str) -> str | None:
    try:
        return _fernet().decrypt(blob.encode()).decode()
    except InvalidToken:
        return None
