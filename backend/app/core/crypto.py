"""Symmetric encryption for secrets at rest (Fernet).

Two keys with different jobs:
- ``credentials``: third-party logins (JKU). Derived from ``CREDENTIALS_KEY``; without it the
  connections feature is off. Kept separate from ``SECRET_KEY`` so the university password cannot
  be decrypted by anyone who only knows the app's session secret.
- ``app``: Drift's own secrets (the TOTP seed). Derived from ``SECRET_KEY``, always available.

Keys are derived with SHA-256 over a purpose label, so the env values can be any long random
string. Backups contain only ciphertext; the keys live in the environment, never in /data.
"""

from __future__ import annotations

import base64
import hashlib
from typing import Literal

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings

Purpose = Literal["credentials", "app"]


class CredentialsUnavailable(RuntimeError):
    """CREDENTIALS_KEY is not configured."""


class DecryptionFailed(RuntimeError):
    """Ciphertext does not match the configured key (key changed or data corrupted)."""


def _fernet(purpose: Purpose) -> Fernet:
    settings = get_settings()
    if purpose == "credentials":
        if not settings.credentials_key:
            raise CredentialsUnavailable("CREDENTIALS_KEY is not configured.")
        material = settings.credentials_key
    else:
        material = settings.secret_key
    digest = hashlib.sha256(f"drift:{purpose}:{material}".encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def credentials_available() -> bool:
    return bool(get_settings().credentials_key)


def encrypt(plaintext: str, purpose: Purpose) -> str:
    return _fernet(purpose).encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt(ciphertext: str, purpose: Purpose, *, ttl: int | None = None) -> str:
    """``ttl`` (seconds) refuses tokens older than that; Fernet stamps the creation time."""
    try:
        return _fernet(purpose).decrypt(ciphertext.encode("ascii"), ttl=ttl).decode("utf-8")
    except InvalidToken as e:
        raise DecryptionFailed("Stored secret cannot be decrypted with the configured key.") from e
