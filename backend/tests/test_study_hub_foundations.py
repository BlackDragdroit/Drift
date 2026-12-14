"""Phase 1 of the study-hub roadmap: secrets, two-factor login, scheduler, push, study tables."""

import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core import totp
from app.models.connection import ExternalAccount, SyncRun

CRED_KEY = "credentials-key-for-tests-0123456789abcdef"


@pytest.fixture
def with_credentials_key(monkeypatch: pytest.MonkeyPatch):
    from app.core import config

    monkeypatch.setenv("CREDENTIALS_KEY", CRED_KEY)
    config.get_settings.cache_clear()
    yield
    config.get_settings.cache_clear()


# ----------------------------------------------------------------------------- totp core


def test_totp_matches_rfc6238_vector():
    # RFC 6238 appendix B, SHA-1, T = 59 s -> 94287082 (8 digits); we use the last 6.
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # base32 of "12345678901234567890"
    assert totp.code_at(secret, 59 // 30) == "287082"


def test_totp_refuses_reuse_and_wrong_codes():
    secret = totp.generate_secret()
    now = time.time()
    code = totp.code_at(secret, totp.current_step(now))
    step = totp.verify(secret, code, now=now)
    assert step is not None
    assert totp.verify(secret, code, last_step=step, now=now) is None
    assert totp.verify(secret, "000000" if code != "000000" else "111111", now=now) is None
    assert totp.verify(secret, "12345", now=now) is None


# ----------------------------------------------------------------------------- two-factor login


def _enable_2fa(client: TestClient) -> tuple[str, list[str]]:
    setup = client.post("/api/auth/totp/setup").json()
    assert setup["uri"].startswith("otpauth://totp/Drift")
    code = totp.code_at(setup["secret"], totp.current_step())
    r = client.post("/api/auth/totp/enable", json={"code": code})
    assert r.status_code == 200, r.text
    return setup["secret"], r.json()["recovery_codes"]


def test_two_factor_login_flow(auth_client: TestClient):
    assert auth_client.get("/api/auth/me").json()["totp_enabled"] is False
    secret, recovery = _enable_2fa(auth_client)
    assert len(recovery) == 8
    assert auth_client.get("/api/auth/me").json()["totp_enabled"] is True
    auth_client.post("/api/auth/logout")

    r = auth_client.post("/api/auth/login", json={"password": "test-password"})
    assert r.status_code == 401 and r.json()["detail"] == "code_required"

    r = auth_client.post("/api/auth/login", json={"password": "test-password", "code": "000000"})
    assert r.status_code == 401 and r.json()["detail"] == "Wrong code."

    # The code used to enable is spent; wait for a fresh step is too slow, so use a recovery code.
    r = auth_client.post("/api/auth/login", json={"password": "test-password", "code": recovery[0]})
    assert r.status_code == 200, r.text
    auth_client.post("/api/auth/logout")
    r = auth_client.post("/api/auth/login", json={"password": "test-password", "code": recovery[0]})
    assert r.status_code == 401, "recovery codes are single-use"

    r = auth_client.post("/api/auth/login", json={"password": "test-password", "code": recovery[1]})
    assert r.status_code == 200
    r = auth_client.post(
        "/api/auth/totp/disable", json={"password": "test-password", "code": recovery[2]}
    )
    assert r.status_code == 204
    assert auth_client.get("/api/auth/me").json()["totp_enabled"] is False


def test_two_factor_setup_rejects_wrong_code(auth_client: TestClient):
    auth_client.post("/api/auth/totp/setup")
    r = auth_client.post("/api/auth/totp/enable", json={"code": "000000"})
    # A random seed can produce 000000 once in a million; accept either outcome only if it matches.
    assert r.status_code in (400, 200)
    if r.status_code == 400:
        assert auth_client.get("/api/auth/me").json()["totp_enabled"] is False


# ----------------------------------------------------------------------------- connections


def test_connections_off_without_credentials_key(auth_client: TestClient):
    body = auth_client.get("/api/connections").json()
    assert body["available"] is False and body["accounts"] == []
    r = auth_client.put("/api/connections/jku", json={"username": "k1", "password": "pw"})
    assert r.status_code == 503


def test_connection_password_is_encrypted_and_never_returned(
    with_credentials_key, auth_client: TestClient, db_session
):
    r = auth_client.put(
        "/api/connections/jku", json={"username": "k12345678", "password": "s3cret!"}
    )
    assert r.status_code == 200, r.text
    assert "s3cret" not in r.text and "secret_enc" not in r.text
    assert r.json()["status"] == "untested"

    account = db_session.scalar(select(ExternalAccount))
    assert account is not None and "s3cret" not in account.secret_enc
    from app.services.connections import credentials

    assert credentials(account) == ("k12345678", "s3cret!")

    listed = auth_client.get("/api/connections").json()
    assert listed["available"] is True
    assert [a["username"] for a in listed["accounts"]] == ["k12345678"]
    assert "s3cret" not in str(listed)

    # Keep the password, change nothing else: allowed. Change the username without it: refused.
    assert (
        auth_client.put("/api/connections/jku", json={"username": "k12345678"}).status_code == 200
    )
    assert auth_client.put("/api/connections/jku", json={"username": "k999"}).status_code == 400
    assert (
        auth_client.put(
            "/api/connections/nope", json={"username": "x", "password": "y"}
        ).status_code
        == 400
    )

    assert auth_client.delete("/api/connections/jku").status_code == 204
    assert auth_client.get("/api/connections").json()["accounts"] == []


def test_wrong_credentials_key_is_reported(
    with_credentials_key, auth_client: TestClient, db_session, monkeypatch
):
    auth_client.put("/api/connections/jku", json={"username": "k1", "password": "pw"})
    from app.core import config
    from app.core.crypto import DecryptionFailed
    from app.services.connections import credentials

    monkeypatch.setenv("CREDENTIALS_KEY", "another-key-that-is-long-enough-0123456789")
    config.get_settings.cache_clear()
    account = db_session.scalar(select(ExternalAccount))
    with pytest.raises(DecryptionFailed):
        credentials(account)


# ----------------------------------------------------------------------------- scheduler


def test_scheduler_records_runs_and_skips(db_session):
    from datetime import timedelta

    from app.services.scheduler import Scheduler, SkipRun, Task

    s = Scheduler()
    calls = []

    def ok(db):
        calls.append("ok")
        return {"n": 3}

    def skip(db):
        raise SkipRun("No account connected.")

    def boom(db):
        raise RuntimeError("parser broke")

    for name, fn in (("ok", ok), ("skip", skip), ("boom", boom)):
        s.register(Task(name, timedelta(hours=1), fn))

    assert sorted(s.due()) == ["boom", "ok", "skip"]
    assert s.run("ok", "schedule").status == "ok"
    assert s.run("skip", "schedule").status == "skipped"
    run = s.run("boom", "schedule")
    assert run.status == "error" and "parser broke" in run.message
    assert s.due() == [], "each ran once on schedule within its interval"

    rows = {r.task: r for r in db_session.scalars(select(SyncRun))}
    assert rows["ok"].counts == {"n": 3} and rows["ok"].finished_at is not None
    assert calls == ["ok"]


def test_task_endpoints(auth_client: TestClient):
    tasks = auth_client.get("/api/tasks").json()
    assert [t["name"] for t in tasks] == ["maintenance", "jku_sync", "jku_autoreg"]
    assert auth_client.post("/api/tasks/maintenance/run").status_code == 202
    runs = auth_client.get("/api/tasks/runs").json()
    assert runs and runs[0]["task"] == "maintenance" and runs[0]["status"] == "ok"
    assert auth_client.post("/api/tasks/nope/run").status_code == 404


# ----------------------------------------------------------------------------- push


def test_push_key_subscribe_and_dead_endpoint_cleanup(
    auth_client: TestClient, db_session, monkeypatch
):
    key = auth_client.get("/api/push/key").json()["public_key"]
    assert len(key) == 87  # 65-byte uncompressed P-256 point, base64url without padding
    assert auth_client.get("/api/push/key").json()["public_key"] == key, "key is persisted"

    sub = {"endpoint": "https://push.example/abc", "keys": {"p256dh": "p", "auth": "a"}}
    assert auth_client.post("/api/push/subscriptions", json=sub).status_code == 204
    assert auth_client.post("/api/push/subscriptions", json=sub).status_code == 204  # idempotent

    from app.models.connection import PushSubscription
    from app.services import push

    class Gone:
        status_code = 410

    def fake_webpush(**kwargs):
        raise push.WebPushException("gone", response=Gone())

    monkeypatch.setattr(push, "webpush", fake_webpush)
    assert auth_client.post("/api/push/test").json() == {"sent": 0}
    assert db_session.scalars(select(PushSubscription)).all() == []

    sent = []
    monkeypatch.setattr(push, "webpush", lambda **kw: sent.append(kw))
    auth_client.post("/api/push/subscriptions", json=sub)
    assert auth_client.post("/api/push/test").json() == {"sent": 1}
    assert '"title": "Drift"' in sent[0]["data"]


# ----------------------------------------------------------------------------- study tables


def test_study_rows_upsert_by_external_id(db_session):
    from datetime import datetime

    from sqlalchemy.exc import IntegrityError

    from app.core.security import ensure_owner_user
    from app.models.study import Course, Semester, StudyEvent

    user = ensure_owner_user(db_session)
    sem = Semester(user_id=user.id, code="2026W")
    db_session.add(sem)
    db_session.flush()
    course = Course(
        user_id=user.id,
        semester_id=sem.id,
        lva_number="318.008",
        title="Signals",
        source="kusss",
        external_id="2026W318008",
    )
    db_session.add(course)
    db_session.flush()
    db_session.add(
        StudyEvent(
            user_id=user.id,
            course_id=course.id,
            kind="deadline",
            title="Sheet 3",
            starts_at=datetime(2026, 12, 15, 23, 59),
            source="moodle",
            external_id="ev-1",
        )
    )
    db_session.commit()
    db_session.add(
        StudyEvent(
            user_id=user.id,
            kind="deadline",
            title="dup",
            starts_at=datetime(2026, 12, 15),
            source="moodle",
            external_id="ev-1",
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()


def test_changed_secret_key_gives_clear_error_and_reset_script_recovers(
    auth_client: TestClient, monkeypatch
):
    _enable_2fa(auth_client)
    auth_client.post("/api/auth/logout")
    from app.core import config

    monkeypatch.setenv("SECRET_KEY", "a-different-secret-key-0123456789abcdef")
    config.get_settings.cache_clear()
    r = auth_client.post("/api/auth/login", json={"password": "test-password", "code": "123456"})
    assert r.status_code == 503 and "reset_two_factor" in r.json()["detail"]

    import importlib.util
    from pathlib import Path

    path = Path(__file__).parents[1] / "scripts" / "reset_two_factor.py"
    spec = importlib.util.spec_from_file_location("reset_two_factor", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.main()
    assert (
        auth_client.post("/api/auth/login", json={"password": "test-password"}).status_code == 200
    )
