"""Two-factor login with an authenticator app (TOTP) plus one-time recovery codes."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core import totp
from app.core.crypto import decrypt, encrypt
from app.core.security import hash_token
from app.models.user import User


class TwoFactorError(ValueError):
    pass


def begin_setup(db: Session, user: User) -> tuple[str, str]:
    """A fresh seed, kept as pending until `confirm_setup` sees a valid code from it."""
    if user.totp_enabled:
        raise TwoFactorError("Two-factor login is already on.")
    secret = totp.generate_secret()
    user.totp_pending_enc = encrypt(secret, "app")
    db.commit()
    return secret, totp.provisioning_uri(secret, user.username)


def confirm_setup(db: Session, user: User, code: str) -> list[str]:
    if not user.totp_pending_enc:
        raise TwoFactorError("Start the setup first.")
    secret = decrypt(user.totp_pending_enc, "app")
    step = totp.verify(secret, code)
    if step is None:
        raise TwoFactorError(
            "That code does not match. Check the time on your phone and try again."
        )
    codes = totp.generate_recovery_codes()
    user.totp_secret_enc = user.totp_pending_enc
    user.totp_pending_enc = None
    user.totp_last_step = step
    user.recovery_codes = [hash_token(c) for c in codes]
    db.commit()
    return codes


def check_code(db: Session, user: User, code: str) -> bool:
    """A current authenticator code (not reused) or an unused recovery code, which is consumed."""
    if not user.totp_secret_enc:
        return True
    step = totp.verify(decrypt(user.totp_secret_enc, "app"), code, last_step=user.totp_last_step)
    if step is not None:
        user.totp_last_step = step
        db.commit()
        return True
    hashed = hash_token(code.strip().lower())
    if hashed in user.recovery_codes:
        user.recovery_codes = [h for h in user.recovery_codes if h != hashed]
        db.commit()
        return True
    return False


def disable(db: Session, user: User) -> None:
    user.totp_secret_enc = None
    user.totp_pending_enc = None
    user.totp_last_step = None
    user.recovery_codes = []
    db.commit()
