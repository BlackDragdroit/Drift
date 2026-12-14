# ruff: noqa: F811  (the `jku` fixture is imported from test_jku_sync)
"""Exam registration (Phase 4a): parsing the exam search, confirm mode, test runs, auto mode.

Runs against the fake JKU session of test_jku_sync; nothing here can reach KUSSS.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.study import ExamOffer, Registration
from app.services.jku import kusss, registration
from app.services.jku.client import JkuError, JkuSession
from tests.test_jku_sync import FakeJku, _run, _setup, exam_search, jku  # noqa: F401


def _offers(client: TestClient) -> dict[str, dict]:
    rows = client.get("/api/study/exam-offers").json()
    return {f"{r['lva_number']} {r['starts_at'][:10]}": r for r in rows}


def _day(d: int) -> str:
    return (date.today() + timedelta(days=d)).isoformat()


def test_parse_exam_offers() -> None:
    today = date.today()
    token, offers = kusss.parse_exam_offers(exam_search(today))
    assert token == "0a1b2c3d4e5f60718293a4b5c6d7e8f9"
    a, b, c = offers
    assert (a.lva_number, a.semester, a.exam_id, a.skz, a.skz_label) == (
        "363.040",
        "2026W",
        "5001",
        "378",
        "033 254",
    )
    assert (a.time_from, a.time_to, a.location, a.capacity, a.registered_count) == (
        "10:00",
        "11:30",
        "HS 3",
        58,
        7,
    )
    assert a.key == f"363.040:2026W:{_day(20)}:10:00"
    assert (b.exam_id, b.capacity, b.note) == (None, None, "Teilprüfung Schaltungstechnik")
    assert a.note == ""
    assert b.window_start.date() == today  # 00:00 Vienna is the previous evening in UTC
    assert c.window_end == datetime(2027, 2, 7, 22, 59)
    _, opened = kusss.parse_exam_offers(exam_search(today, b_open=True))
    assert opened[1].exam_id == "5002"


def test_client_sends_only_a_well_formed_registration() -> None:
    s = JkuSession(cookies=[], pause=0)
    for token, exam, skz in (
        ("zz", "1", "378"),
        ("0a1b2c3d4e", "1;x", "378"),
        ("0a1b2c3d", "1", ""),
    ):
        with pytest.raises(JkuError):
            s.register_exam(token, exam, skz)
    with pytest.raises(JkuError):
        s.kusss("examinationregunreg.action")


def test_sync_lists_exam_offers(auth_client: TestClient, db_session: Session, jku: FakeJku) -> None:
    _setup(db_session)
    counts = _run(db_session)
    assert counts["exam_offers"] == 3
    offers = _offers(auth_client)
    a, b = offers[f"363.040 {_day(20)}"], offers[f"363.040 {_day(40)}"]
    assert (a["state"], a["skz_label"], a["subject_id"] is not None) == ("open", "033 254", True)
    assert b["state"] == "upcoming"
    assert offers["335.022 2027-02-10"]["state"] == "registered"
    assert "examinationreg.action" not in jku.requests  # the sync never registers


def test_confirm_mode(auth_client: TestClient, db_session: Session, jku: FakeJku) -> None:
    _setup(db_session)
    _run(db_session)
    a = _offers(auth_client)[f"363.040 {_day(20)}"]
    url = f"/api/study/exam-offers/{a['id']}/register"

    # The key the learner confirmed must match.
    r = auth_client.post(url, json={"key": a["key"].replace("10:00", "12:00")})
    assert r.status_code == 409 and jku.posted == []

    # A test run checks everything against KUSSS but sends nothing.
    r = auth_client.post(url, json={"key": a["key"], "dry_run": True})
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "open" and "Nothing was sent" in r.json()["last_message"]
    assert jku.posted == []

    r = auth_client.post(url, json={"key": a["key"]})
    assert r.status_code == 200, r.text
    assert (r.json()["state"], r.json()["last_ok"]) == ("registered", True)
    assert jku.posted == [("0a1b2c3d4e5f60718293a4b5c6d7e8f9", "5001", "378")]
    reg = db_session.scalar(select(Registration))
    assert reg.log[-1]["kusss"] == "Anmeldung erfolgreich."

    # Again: KUSSS already lists it, so nothing is sent a second time.
    assert auth_client.post(url, json={"key": a["key"]}).status_code == 200
    assert len(jku.posted) == 1


def test_confirm_mode_failures(auth_client: TestClient, db_session: Session, jku: FakeJku) -> None:
    _setup(db_session)
    _run(db_session)
    offers = _offers(auth_client)
    b = offers[f"363.040 {_day(40)}"]
    r = auth_client.post(f"/api/study/exam-offers/{b['id']}/register", json={"key": b["key"]})
    assert r.status_code == 409 and "not open" in r.json()["detail"]

    jku.confirm_registration = False
    a = offers[f"363.040 {_day(20)}"]
    r = auth_client.post(f"/api/study/exam-offers/{a['id']}/register", json={"key": a["key"]})
    assert r.status_code == 409
    assert r.json()["detail"] == "KUSSS did not confirm the registration: Anmeldung nicht möglich."
    assert _offers(auth_client)[f"363.040 {_day(20)}"]["last_ok"] is False


def test_auto_mode_registers_when_the_window_opens(
    auth_client: TestClient, db_session: Session, jku: FakeJku
) -> None:
    from app.services.scheduler import scheduler

    _setup(db_session)
    _run(db_session)
    b = _offers(auth_client)[f"363.040 {_day(40)}"]
    r = auth_client.put(
        f"/api/study/exam-offers/{b['id']}/auto", json={"key": b["key"], "on": True}
    )
    assert r.status_code == 200 and r.json()["auto"] is True

    # Not due yet (opens tomorrow): a quiet no-op that leaves no run behind.
    assert scheduler.run("jku_autoreg", "schedule") is None
    assert jku.posted == []

    # The window opens.
    offer = db_session.get(ExamOffer, b["id"])
    offer.window_start = datetime.utcnow() - timedelta(minutes=1)
    db_session.commit()
    jku.pages["szsearchexam.action"] = exam_search(date.today(), b_open=True)
    run = scheduler.run("jku_autoreg", "schedule")
    assert run is not None and run.status == "ok", run and run.message
    assert run.counts == {"registered": 1}
    assert [p[1] for p in jku.posted] == ["5002"]
    assert ("Registered: Machine Learning Basics", "Drift registered you in KUSSS.") in jku.sent
    after = _offers(auth_client)[f"363.040 {_day(40)}"]
    assert (after["state"], after["auto_status"]) == ("registered", "registered")


def test_auto_mode_gives_up_when_it_does_not_open(
    auth_client: TestClient, db_session: Session, jku: FakeJku, monkeypatch: pytest.MonkeyPatch
) -> None:
    _setup(db_session)
    _run(db_session)
    b = _offers(auth_client)[f"363.040 {_day(40)}"]
    auth_client.put(f"/api/study/exam-offers/{b['id']}/auto", json={"key": b["key"], "on": True})
    offer = db_session.get(ExamOffer, b["id"])
    offer.window_start = datetime.utcnow() - timedelta(minutes=1)
    db_session.commit()
    monkeypatch.setattr(registration, "POLL_FOR", timedelta(0))
    assert registration.auto_task(db_session) == {"failed": 1}
    assert jku.posted == []
    assert jku.sent[-1] == (
        "Not registered: Machine Learning Basics",
        "Registration did not open in time.",
    )


def test_auto_mode_refuses_a_registered_exam(
    auth_client: TestClient, db_session: Session, jku: FakeJku
) -> None:
    _setup(db_session)
    _run(db_session)
    c = _offers(auth_client)["335.022 2027-02-10"]
    r = auth_client.put(
        f"/api/study/exam-offers/{c['id']}/auto", json={"key": c["key"], "on": True}
    )
    assert r.status_code == 409
