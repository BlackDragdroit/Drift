"""Stored third-party logins. The password is encrypted with the credentials key and only ever
decrypted inside a sync task; the API never returns it."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.crypto import decrypt, encrypt
from app.models.connection import ExternalAccount
from app.models.user import User

PROVIDERS = {"jku": "JKU (Moodle + KUSSS)"}


class ConnectionInputError(ValueError):
    pass


def get_account(db: Session, user: User, provider: str) -> ExternalAccount | None:
    return db.scalar(
        select(ExternalAccount).where(
            ExternalAccount.user_id == user.id, ExternalAccount.provider == provider
        )
    )


def list_accounts(db: Session, user: User) -> list[ExternalAccount]:
    return list(
        db.scalars(
            select(ExternalAccount)
            .where(ExternalAccount.user_id == user.id)
            .order_by(ExternalAccount.provider)
        )
    )


def save_account(
    db: Session, user: User, provider: str, username: str, password: str | None
) -> ExternalAccount:
    if provider not in PROVIDERS:
        raise ConnectionInputError(f"Unknown provider {provider!r}.")
    account = get_account(db, user, provider)
    if account is None:
        if not password:
            raise ConnectionInputError("A password is required for a new connection.")
        account = ExternalAccount(
            user_id=user.id, provider=provider, username=username, secret_enc=""
        )
        db.add(account)
    elif username != account.username and not password:
        raise ConnectionInputError("Enter the password again when changing the username.")
    account.username = username
    if password:
        account.secret_enc = encrypt(password, "credentials")
        account.status = "untested"
        account.last_error = ""
    db.commit()
    db.refresh(account)
    return account


def delete_account(db: Session, user: User, provider: str) -> bool:
    account = get_account(db, user, provider)
    if account is None:
        return False
    db.delete(account)
    db.commit()
    return True


def credentials(account: ExternalAccount) -> tuple[str, str]:
    """(username, password) for a sync task. Keep the result in local scope only."""
    return account.username, decrypt(account.secret_enc, "credentials")
