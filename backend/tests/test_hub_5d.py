"""Phase 5d: the calendar asks for events of a date range, done ones included."""

from __future__ import annotations

from datetime import datetime

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.study import StudyEvent
from app.models.user import User


def test_events_for_a_range(auth_client: TestClient, db_session: Session) -> None:
    user = db_session.scalar(select(User))
    for day, kind, done in ((3, "lecture", False), (10, "deadline", True), (20, "exam", False)):
        db_session.add(
            StudyEvent(
                user_id=user.id,
                kind=kind,
                title=f"{kind} {day}",
                starts_at=datetime(2030, 3, day, 9),
                done=done,
                source="kusss",
                external_id=f"t{day}",
            )
        )
    db_session.commit()

    def titles(**query: object) -> list[str]:
        r = auth_client.get("/api/study/events", params=query)
        assert r.status_code == 200, r.text
        return [e["title"] for e in r.json()]

    month = {"start": "2030-03-01T00:00:00+01:00", "end": "2030-04-01T00:00:00+02:00"}
    assert titles(**month, include_lectures=True, include_done=True) == [
        "lecture 3",
        "deadline 10",
        "exam 20",
    ]
    assert titles(**month) == ["exam 20"]
    # Times with an offset are compared in UTC: 09:00 UTC is 10:00 in Vienna.
    assert titles(start="2030-03-20T10:30:00+01:00", end="2030-03-21T00:00:00+01:00") == []
    assert titles(start="2030-03-20T09:30:00+01:00", end="2030-03-21T00:00:00+01:00") == ["exam 20"]
    # Ranges are capped; reversed ones are refused.
    r = auth_client.get(
        "/api/study/events", params={"start": "2030-01-01T00:00:00Z", "end": "2030-06-01T00:00:00Z"}
    )
    assert r.status_code == 422
    r = auth_client.get(
        "/api/study/events", params={"start": "2030-03-02T00:00:00Z", "end": "2030-03-01T00:00:00Z"}
    )
    assert r.status_code == 422
