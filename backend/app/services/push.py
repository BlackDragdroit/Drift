"""Web Push to the installed PWA (and any browser that subscribed).

The VAPID key pair is created on first use and kept in the data directory (it is not a secret
anyone else needs, and keeping it across restarts keeps existing subscriptions valid). Dead
subscriptions (404/410 from the push service) are removed.
"""

from __future__ import annotations

import base64
import json
import logging
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from pywebpush import WebPushException, webpush
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.base import utcnow
from app.models.connection import PushSubscription

log = logging.getLogger("app.push")


def _key_path() -> Path:
    return get_settings().data_dir / "vapid_private.pem"


def _private_key() -> ec.EllipticCurvePrivateKey:
    path = _key_path()
    if not path.exists():
        key = ec.generate_private_key(ec.SECP256R1())
        path.write_bytes(
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
        )
        path.chmod(0o600)
    loaded = serialization.load_pem_private_key(path.read_bytes(), password=None)
    assert isinstance(loaded, ec.EllipticCurvePrivateKey)
    return loaded


def public_key() -> str:
    """The applicationServerKey for `pushManager.subscribe` (base64url, uncompressed point)."""
    raw = (
        _private_key()
        .public_key()
        .public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    )
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def subscribe(
    db: Session, user_id: int, endpoint: str, p256dh: str, auth: str, user_agent: str
) -> PushSubscription:
    sub = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == endpoint))
    if sub is None:
        sub = PushSubscription(user_id=user_id, endpoint=endpoint, p256dh=p256dh, auth=auth)
        db.add(sub)
    sub.user_id, sub.p256dh, sub.auth, sub.failures = user_id, p256dh, auth, 0
    sub.user_agent = user_agent[:255]
    db.commit()
    return sub


def unsubscribe(db: Session, endpoint: str) -> None:
    sub = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == endpoint))
    if sub is not None:
        db.delete(sub)
        db.commit()


def notify(
    db: Session, user_id: int, title: str, body: str = "", url: str = "/", tag: str | None = None
) -> int:
    """Send to every device of the user; returns how many accepted it."""
    _private_key()  # make sure the key file exists before pywebpush reads it
    payload = json.dumps({"title": title, "body": body, "url": url, "tag": tag})
    sent = 0
    subs = db.scalars(select(PushSubscription).where(PushSubscription.user_id == user_id)).all()
    for sub in subs:
        try:
            webpush(
                subscription_info={
                    "endpoint": sub.endpoint,
                    "keys": {"p256dh": sub.p256dh, "auth": sub.auth},
                },
                data=payload,
                vapid_private_key=str(_key_path()),
                vapid_claims={"sub": get_settings().push_contact},
                ttl=24 * 3600,
            )
            sub.failures, sub.last_used_at = 0, utcnow()
            sent += 1
        except WebPushException as e:
            status = e.response.status_code if e.response is not None else None
            if status in (404, 410):
                db.delete(sub)
            else:
                sub.failures += 1
                log.warning("Push to subscription %s failed (%s): %s", sub.id, status, e)
    db.commit()
    return sent
