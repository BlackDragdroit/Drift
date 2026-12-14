"""Phase 5a: plans can be paused or closed; subjects can be created from courses."""

# ruff: noqa: F811  (the `jku` fixture is imported from test_jku_sync)
from __future__ import annotations

from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.study import Course
from app.models.subject import Subject
from tests.test_jku_sync import FakeJku, _run, jku  # noqa: F401
from tests.test_phase4 import import_plan


def _today_ids(client: TestClient) -> tuple[set[int], set[int]]:
    d = client.get("/api/dashboard").json()
    nodes = {n["node_id"] for k in ("due_today", "ready", "in_progress") for n in d[k]}
    return nodes, {e["plan_id"] for e in d["exams"]}


def test_paused_and_closed_plans_leave_today(auth_client: TestClient) -> None:
    plan = import_plan(auth_client)
    exam = (date.today() + timedelta(days=20)).isoformat()
    assert (
        auth_client.patch(f"/api/plans/{plan['id']}", json={"exam_date": exam}).status_code == 200
    )
    nodes, exams = _today_ids(auth_client)
    assert nodes and exams == {plan["id"]}

    for status in ("paused", "done"):
        r = auth_client.patch(f"/api/plans/{plan['id']}", json={"status": status})
        assert r.status_code == 200 and r.json()["status"] == status
        assert _today_ids(auth_client) == (set(), set())
        # The plan itself, its topics and progress are untouched.
        assert len(auth_client.get(f"/api/plans/{plan['id']}").json()["nodes"]) == len(
            plan["nodes"]
        )

    auth_client.patch(f"/api/plans/{plan['id']}", json={"status": "active"})
    assert _today_ids(auth_client)[1] == {plan["id"]}
    assert auth_client.patch(f"/api/plans/{plan['id']}", json={"status": "gone"}).status_code == 422
    subject = auth_client.get(f"/api/subjects/{plan['subject_id']}").json()
    assert subject["plans"][0]["status"] == "active"


def test_subjects_from_courses(auth_client: TestClient, db_session: Session, jku: FakeJku) -> None:
    from app.models.user import User
    from app.services import connections

    user = db_session.scalar(select(User))
    connections.save_account(db_session, user, "jku", "k00000000", "pw")
    _run(db_session)  # no subjects yet: nothing gets auto-linked
    courses = {c.lva_number: c for c in db_session.scalars(select(Course))}
    assert all(c.subject_id is None for c in courses.values())

    # One course on its own.
    r = auth_client.post(
        "/api/study/subjects-from-courses", json={"course_ids": [courses["363.040"].id]}
    )
    assert r.json() == {"created": 1, "linked": 1}
    # Already linked now: refused instead of creating a second subject.
    r = auth_client.post(
        "/api/study/subjects-from-courses", json={"course_ids": [courses["363.040"].id]}
    )
    assert r.status_code == 409

    # All the rest at once.
    r = auth_client.post("/api/study/subjects-from-courses", json={})
    assert r.json() == {"created": 3, "linked": 3}
    db_session.expire_all()
    subjects = {s.name: s for s in db_session.scalars(select(Subject))}
    assert set(subjects) == {
        "Machine Learning Basics",
        "Technische Mechanik 1",
        "Chinesisch A1.1",
        "Signale und Systeme",
    }
    assert len({s.color for s in subjects.values()}) == 4
    linked = {c.lva_number: c.subject_id for c in db_session.scalars(select(Course))}
    assert linked["363.040"] == subjects["Machine Learning Basics"].id
    assert all(linked.values())
    assert all(c.subject_locked for c in db_session.scalars(select(Course)))
    assert auth_client.post("/api/study/subjects-from-courses", json={}).json() == {
        "created": 0,
        "linked": 0,
    }
