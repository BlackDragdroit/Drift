"""JKU sync: parsers against anonymised fixtures, the sync against a fake JKU session, the API."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.services.jku import kusss, moodle
from app.services.jku.client import JkuError, JkuSession, LoginRejected, SessionExpired
from tests.pdf_fixtures import make_text_pdf

FIX = Path(__file__).parent / "fixtures" / "jku"
BASE = "https://www.kusss.jku.at/kusss/"


def page(name: str) -> str:
    html = (FIX / name).read_text(encoding="utf-8")
    return html.replace("<!--MENU-->", (FIX / "kusss_menu.html").read_text(encoding="utf-8"))


def calendar(d1: date, d2: date) -> str:
    text = (FIX / "kusss_calendar.ics").read_text(encoding="utf-8")
    return text.replace("{D1}", d1.strftime("%Y%m%d")).replace("{D2}", d2.strftime("%Y%m%d"))


def exam_search(today: date, *, b_open: bool = False) -> str:
    """The exam search page: A open now, B opening tomorrow (or open), C already registered."""
    f = lambda d: (today + timedelta(days=d)).strftime("%d.%m.%Y")  # noqa: E731
    html = page("kusss_szsearchexam.html")
    b_select = '<input name="examreg_action.5002" type="checkbox"/>' if b_open else "--"
    b_skz = (
        '<select name="skz.5002"><option selected="selected" value="378">033 254</option></select>'
        if b_open
        else "--"
    )
    for k, v in {
        "{EA}": f(20),
        "{WAS}": f(-5),
        "{WAE}": f(10),
        "{EB}": f(40),
        "{WBS}": f(1),
        "{WBE}": f(30),
        "{B_SELECT}": b_select,
        "{B_SKZ}": b_skz,
    }.items():
        html = html.replace(k, v)
    return html


def moodle_answers(t1: int, t2: int) -> dict[str, Any]:
    raw = (FIX / "moodle_ajax.json").read_text(encoding="utf-8")
    return json.loads(raw.replace("{T1}", str(t1)).replace("{T2}", str(t2)))


# --------------------------------------------------------------------------- parsers


def test_parse_my_courses() -> None:
    term, courses = kusss.parse_my_courses(page("kusss_listmystudentlvas.html"), BASE)
    assert term == "2026W"
    assert [c.lva_number for c in courses] == ["363.040", "359.001", "534.C01", "335.022"]
    ml = courses[0]
    assert (ml.title, ml.kind, ml.ects) == ("Machine Learning Basics", "KV", 6.0)
    assert ml.url == BASE + "sz-lvadetail-overview.action?courseId=363040%2C2026W"


def test_parse_grades() -> None:
    grades = {
        (g.lva_number, g.graded_on): g for g in kusss.parse_grades(page("kusss_gradeinfo.html"))
    }
    assert len(grades) == 5
    tm = grades[("359.001", date(2026, 12, 1))]
    assert (tm.value, tm.passed, tm.preliminary, tm.semester) == (2.0, True, True, "2026W")
    cls = grades[("318.008", date(2026, 10, 20))]
    assert (cls.value, cls.passed) == (None, True)
    failed = grades[("382.028", date(2026, 7, 16))]
    assert (failed.value, failed.passed) == (5.0, False)
    assert grades[("357.121", date(2026, 7, 2))].title == "Mathematik 2 f. Mechatronik"


def test_parse_exam_registrations() -> None:
    regs = kusss.parse_exam_registrations(page("kusss_szexaminationlist.html"))
    assert [(r.lva_number, r.on, r.time, r.location) for r in regs] == [
        ("335.022", date(2027, 2, 10), "10:15–13:30", "HS 1"),
        ("359.001", date(2027, 2, 3), "08:30–10:00", "HS 2"),
    ]
    # 23:59 Vienna (CET) is 22:59 UTC.
    assert regs[0].signoff_until == datetime(2027, 2, 7, 22, 59)


def test_parse_calendar() -> None:
    assert kusss.calendar_url(page("kusss_ical-multi-form-sz.html")).startswith(
        "https://www.kusss.jku.at/kusss/published-calendar.action?token=TESTTOKEN"
    )
    events = kusss.parse_calendar(calendar(date(2027, 1, 11), date(2027, 1, 13)))
    by_uid = {e.uid: e for e in events}
    exam = by_uid["at-jku-kusss-exam-2001"]
    assert (exam.kind, exam.title, exam.lva_number, exam.semester) == (
        "exam",
        "Signale und Systeme",
        "335.022",
        "2026W",
    )
    assert exam.starts_at == datetime(2027, 2, 10, 9, 15)  # 10:15 CET
    assert "Abmeldeschluss: 07.02.2027 23:59" in exam.detail
    lecture = by_uid["at-jku-kusss-coursedate-1001"]
    assert (lecture.kind, lecture.title, lecture.location) == (
        "lecture",
        "Machine Learning Basics",
        "MT 226",
    )


def test_parse_errors_stop_instead_of_guessing() -> None:
    with pytest.raises(kusss.ParseError):
        kusss.parse_my_courses("<html>Wartungsarbeiten</html>", BASE)
    with pytest.raises(kusss.ParseError):
        kusss.parse_grades("<html><table><tr><td>x</td></tr></table></html>")
    with pytest.raises(kusss.ParseError):
        kusss.parse_calendar("<html>login</html>")
    with pytest.raises(kusss.ParseError):
        moodle.ajax_data({"error": True, "exception": {"errorcode": "nopermission"}}, "x")


@pytest.mark.parametrize(
    ("shortname", "expected"),
    [
        ("2026W318008", ("2026W", ["318.008"])),
        (
            "2026W335014/5/22/23/26/30",
            ("2026W", ["335.014", "335.015", "335.022", "335.023", "335.026", "335.030"]),
        ),
        ("2026W359002-4", ("2026W", ["359.002", "359.003", "359.004"])),
        ("2026W534C01", ("2026W", ["534.C01"])),
        ("sok_medSB Psych MedEng", ("", [])),
    ],
)
def test_moodle_shortnames(shortname: str, expected: tuple[str, list[str]]) -> None:
    assert moodle.lva_numbers(shortname) == expected


def test_moodle_events_and_files() -> None:
    a = moodle_answers(1_900_000_000, 1_900_100_000)
    events = moodle.parse_events(a["actions"]["data"], a["upcoming"]["data"])
    assert sorted((e.id, e.kind) for e in events) == [
        (7001, "deadline"),
        (7002, "deadline"),
        (7004, "other"),
    ]
    files = moodle.parse_course_files(json.loads(a["state_501"]["data"]))
    assert [(f.cm_id, f.section) for f in files] == [(8001, "Unterlagen"), (8002, "Unterlagen")]


def test_kusss_allowlist_refuses_everything_else() -> None:
    s = JkuSession(cookies=[], pause=0)
    for bad in ("disenroll-study.action", "examinationregunreg.action", "logout.action"):
        with pytest.raises(JkuError):
            s.kusss(bad)


# --------------------------------------------------------------------------- sync


class FakeJku:
    """Stands in for JkuSession: canned pages, records what was asked."""

    def __init__(self, tmp: Path) -> None:
        today = date.today()
        self.d1, self.d2 = today + timedelta(days=2), today + timedelta(days=3)
        now = int(datetime.now().timestamp())
        self.answers = moodle_answers(now + 3 * 86400, now + 5 * 86400)
        self.pages = {
            n: page(f"kusss_{n.replace('.action', '')}.html")
            for n in (
                "listmystudentlvas.action",
                "gradeinfo.action",
                "szexaminationlist.action",
                "ical-multi-form-sz.action",
            )
        }
        self.pages["szsearchexam.action"] = exam_search(today)
        self.calendar = calendar(self.d1, self.d2)
        self.posted: list[tuple[str, str, str]] = []
        self.confirm_registration = True
        self.pdf = make_text_pdf(tmp / "slides.pdf", pages=2).read_bytes()
        self.requests: list[str] = []
        self.expire_once = False

    def kusss(self, name: str, params: Any = None) -> str:
        self.requests.append(name)
        if self.expire_once:
            self.expire_once = False
            raise SessionExpired("gone")
        return self.pages[name]

    def register_exam(self, token: str, exam_id: str, skz: str) -> str:
        self.requests.append("examinationreg.action")
        self.posted.append((token, exam_id, skz))
        if self.confirm_registration:
            exam_on = {"5001": 20, "5002": 40}[exam_id]
            day = (date.today() + timedelta(days=exam_on)).strftime("%d.%m.%Y")
            row = (
                '<tr class="darkcell"><td><strong>Machine Learning Basics (363040,2026W)</strong>'
                f"</td><td>{day}</td><td>10:00 - 11:30 Uhr/HS 3</td><td>033 254</td><td>"
                f'<input name="signoff_registration_action.{exam_id}" type="submit"/></td></tr>'
            )
            key = "szexaminationlist.action"
            self.pages[key] = self.pages[key].replace("</table></form>", row + "</table></form>")
            return '<html><div class="successmessage">Anmeldung erfolgreich.</div></html>'
        return '<html><div class="errormessage">Anmeldung nicht möglich.</div></html>'

    def kusss_calendar(self, url: str) -> str:
        self.requests.append("calendar")
        return self.calendar

    def moodle_ajax(self, *calls: tuple[str, dict[str, Any]]) -> list[Any]:
        out = []
        for method, args in calls:
            self.requests.append(method)
            if method == moodle.COURSES_CALL[0]:
                out.append(self.answers["courses"])
            elif method == moodle.ACTION_EVENTS_CALL[0]:
                out.append(self.answers["actions"])
            elif method == moodle.UPCOMING_CALL[0]:
                out.append(self.answers["upcoming"])
            else:
                out.append(
                    self.answers.get(
                        f"state_{args['courseid']}", {"error": False, "data": '{"cm": []}'}
                    )
                )
        return out

    def moodle_pdf(self, url: str, max_bytes: int) -> tuple[str, str, bytes]:
        self.requests.append(url)
        if url.endswith("8001"):
            return "ok", "folien-1.pdf", self.pdf
        return "not_pdf", "code.zip", b""

    def close(self) -> None:
        pass


@pytest.fixture
def jku(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FakeJku:
    from app.core import config

    monkeypatch.setenv("CREDENTIALS_KEY", "test-credentials-key-0123456789abcdef")
    config.get_settings.cache_clear()
    fake = FakeJku(tmp_path)
    logins: list[bool] = []

    def opener(account_id: int, username: str, password: str, *, fresh: bool = False) -> FakeJku:
        assert (username, password) == ("k00000000", "pw")
        logins.append(fresh)
        if getattr(fake, "reject", False):
            raise LoginRejected("JKU rejected the username or password.")
        return fake

    fake.logins = logins  # type: ignore[attr-defined]
    monkeypatch.setattr("app.services.jku.sync.open_session", opener)
    monkeypatch.setattr("app.services.jku.registration.open_session", opener)
    monkeypatch.setattr("app.services.jku.registration._sleep", lambda s: None)
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(
        "app.services.push.notify",
        lambda db, user_id, title, body="", url="/", tag=None: sent.append((title, body)) or 1,
    )
    fake.sent = sent  # type: ignore[attr-defined]
    return fake


def _setup(db: Session) -> tuple[Any, Any]:
    from app.models.plan import Plan
    from app.models.subject import Subject
    from app.models.user import User
    from app.services import connections

    user = db.scalar(select(User))
    if user is None:
        user = User(id=1)
        db.add(user)
        db.commit()
    ml = Subject(user_id=user.id, name="Machine Learning", slug="ml")
    sig = Subject(user_id=user.id, name="Signale und Systeme", slug="sig")
    db.add_all([ml, sig])
    db.flush()
    db.add(Plan(subject_id=sig.id, key="sig", title="Signale"))
    db.commit()
    connections.save_account(db, user, "jku", "k00000000", "pw")
    return user, (ml, sig)


def _run(db: Session) -> dict[str, Any]:
    from app.services.scheduler import scheduler

    run = scheduler.run("jku_sync", "manual")
    assert run is not None
    assert run.status == "ok", run.message
    return run.counts


def test_sync_writes_courses_events_grades_files(
    auth_client: TestClient, db_session: Session, jku: FakeJku
) -> None:
    from app.models.document import Document
    from app.models.plan import Plan
    from app.models.study import Course, Grade, StudyEvent, SyncedFile

    user, (ml, sig) = _setup(db_session)
    counts = _run(db_session)
    assert counts["courses"] == 4 and counts["grades"] == 5
    assert "problems" not in counts
    db_session.expire_all()

    courses = {c.lva_number: c for c in db_session.scalars(select(Course))}
    assert courses["363.040"].subject_id == ml.id  # "Machine Learning" ~ "Machine Learning Basics"
    assert courses["335.022"].subject_id == sig.id
    assert courses["534.C01"].subject_id is None
    assert courses["363.040"].moodle_course_id == 501
    assert courses["359.001"].moodle_course_id == 503  # range 359001-4

    events = list(db_session.scalars(select(StudyEvent)))
    exams = {e.external_id: e for e in events if e.kind == "exam"}
    assert exams["at-jku-kusss-exam-2001"].status == "registered"
    assert exams["at-jku-kusss-exam-2002"].status == ""
    # Registered, but not in the calendar feed: added from the registration list.
    assert exams["reg:359.001:2027-02-03"].status == "registered"
    assert not any(e.external_id == "at-jku-kusss-coursedate-0999" for e in events)  # too old
    deadlines = [e for e in events if e.kind == "deadline"]
    assert {d.external_id for d in deadlines} == {"7001", "7002"}
    assert not any(e.title == "Zoom VL" for e in events)

    plan = db_session.scalar(select(Plan).where(Plan.subject_id == sig.id))
    assert plan.exam_date == date(2027, 2, 10)

    assert db_session.scalar(select(Grade).where(Grade.lva_number == "359.001")).preliminary
    files = {f.external_id: (f.outcome, f.section) for f in db_session.scalars(select(SyncedFile))}
    assert files == {"8001": ("listed", "Unterlagen"), "8002": ("listed", "Unterlagen")}
    assert db_session.query(Document).count() == 0  # listing downloads nothing
    assert not any("resource" in r for r in jku.requests)
    assert jku.sent == []  # first run: no flood of notifications
    assert "disenroll-study.action" not in jku.requests

    # Second run: nothing duplicated, files not fetched again; a new grade is announced.
    jku.requests.clear()
    jku.pages["gradeinfo.action"] = jku.pages["gradeinfo.action"].replace(
        "</table>\n<h3>Prüfungen",
        "<tr><td>10.12.2026</td><td>Machine Learning Basics (363040,2026W)</td><td>sehr gut</td>"
        "<td>281MLB</td><td>KV</td><td>6,00</td><td>4,00</td><td>254</td></tr></table>\n<h3>Prüfungen",
    )
    jku.calendar = jku.calendar.replace(
        "UID:at-jku-kusss-coursedate-1002", "UID:at-jku-kusss-coursedate-1003"
    )
    counts = _run(db_session)
    assert counts["grades_new"] == 1 and counts["events_removed"] == 1
    assert (
        db_session.query(StudyEvent).filter_by(external_id="at-jku-kusss-coursedate-1002").count()
        == 0
    )
    assert db_session.query(SyncedFile).count() == 2
    assert not any("resource" in r for r in jku.requests)
    assert jku.sent == [("New grade: Machine Learning Basics", "sehr gut")]


def test_expired_session_logs_in_again(
    auth_client: TestClient, db_session: Session, jku: FakeJku
) -> None:
    _setup(db_session)
    jku.expire_once = True
    _run(db_session)
    assert jku.logins == [False, True]


def test_wrong_password_stops_retrying(
    auth_client: TestClient, db_session: Session, jku: FakeJku
) -> None:
    from app.models.connection import ExternalAccount
    from app.services.scheduler import scheduler

    user, _ = _setup(db_session)
    jku.reject = True  # type: ignore[attr-defined]
    run = scheduler.run("jku_sync", "manual")
    assert run.status == "error" and "rejected" in run.message
    run = scheduler.run("jku_sync", "manual")
    assert run.status == "skipped"  # no second login attempt with a known-bad password
    assert jku.logins == [False]
    db_session.expire_all()
    assert db_session.scalar(select(ExternalAccount)).status == "error"
    # A new password clears the block.
    r = auth_client.put("/api/connections/jku", json={"username": "k00000000", "password": "pw"})
    assert r.status_code == 200
    jku.reject = False  # type: ignore[attr-defined]
    assert scheduler.run("jku_sync", "manual").status == "ok"


def test_a_broken_page_skips_only_its_step(
    auth_client: TestClient, db_session: Session, jku: FakeJku
) -> None:
    from app.models.study import Grade

    _setup(db_session)
    jku.pages["gradeinfo.action"] = page("kusss_menu.html") + "<p>Wartung</p>"
    counts = _run(db_session)
    assert counts["courses"] == 4
    assert any(p.startswith("grades:") for p in counts["problems"])
    assert db_session.query(Grade).count() == 0
    status = auth_client.get("/api/study/status").json()
    assert status["account_status"] == "warning" and status["problems"]


def test_study_api(auth_client: TestClient, db_session: Session, jku: FakeJku) -> None:
    _, (ml, sig) = _setup(db_session)
    _run(db_session)

    status = auth_client.get("/api/study/status").json()
    assert status["connected"] and status["account_status"] == "ok"
    assert status["last_run"]["status"] == "ok"

    courses = auth_client.get("/api/study/courses").json()
    chinese = next(c for c in courses if c["lva_number"] == "534.C01")
    ml_course = next(c for c in courses if c["lva_number"] == "363.040")
    assert ml_course["moodle_url"] == "https://moodle.jku.at/course/view.php?id=501"
    assert ml_course["next_event"]["kind"] in ("lecture", "deadline", "other", "exam")

    r = auth_client.patch(f"/api/study/courses/{ml_course['id']}", json={"subject_id": None})
    assert r.status_code == 200 and r.json()["subject_locked"] and r.json()["subject_id"] is None
    r = auth_client.patch(f"/api/study/courses/{chinese['id']}", json={"subject_id": 9999})
    assert r.status_code == 404
    _run(db_session)  # an unlinked, locked course stays unlinked
    again = next(
        c for c in auth_client.get("/api/study/courses").json() if c["id"] == ml_course["id"]
    )
    assert again["subject_id"] is None

    events = auth_client.get("/api/study/events", params={"days": 120}).json()
    kinds = {e["kind"] for e in events}
    assert "lecture" not in kinds and {"exam", "deadline"} <= kinds
    with_lectures = auth_client.get(
        "/api/study/events", params={"days": 120, "include_lectures": True}
    ).json()
    assert any(e["kind"] == "lecture" for e in with_lectures)
    deadline = next(e for e in events if e["kind"] == "deadline")
    assert auth_client.patch(f"/api/study/events/{deadline['id']}", json={"done": True}).json()[
        "done"
    ]
    assert deadline["id"] not in [
        e["id"] for e in auth_client.get("/api/study/events", params={"days": 120}).json()
    ]
    sig_events = auth_client.get(
        "/api/study/events", params={"days": 120, "subject_id": sig.id}
    ).json()
    assert sig_events and all(e["subject_id"] == sig.id for e in sig_events)

    grades = auth_client.get("/api/study/grades").json()
    # Passed, final grades: 1 ECTS (no grade) + 4.5 ECTS "3" + 1.5 ECTS "1"; preliminary and failed ones not counted.
    assert grades["ects_passed"] == 7.0
    assert grades["average"] == 2.5
    assert [s["code"] for s in grades["semesters"]] == ["2026W", "2026S", "2025W"]


def test_file_import_on_demand(auth_client: TestClient, db_session: Session, jku: FakeJku) -> None:
    from app.models.document import Document
    from app.models.study import Course, SyncedFile

    _, (ml, _sig) = _setup(db_session)
    _run(db_session)
    course = db_session.scalar(select(Course).where(Course.lva_number == "363.040"))
    listed = auth_client.get(f"/api/study/courses/{course.id}/files").json()
    assert [f["name"] for f in listed] == ["Folien Woche 1", "Beispielcode"]
    assert (
        next(c for c in auth_client.get("/api/study/courses").json() if c["id"] == course.id)[
            "file_count"
        ]
        == 2
    )

    pdf = next(f for f in listed if f["name"] == "Folien Woche 1")
    r = auth_client.post(f"/api/study/files/{pdf['id']}/import")
    assert r.status_code == 200, r.text
    assert r.json()["outcome"] == "imported" and r.json()["document_id"]
    doc = db_session.scalar(select(Document))
    assert (doc.subject_id, doc.title, doc.page_count) == (ml.id, "Folien Woche 1", 2)
    # Adding again is a no-op.
    assert auth_client.post(f"/api/study/files/{pdf['id']}/import").json()["document_id"] == doc.id

    code = next(f for f in listed if f["name"] == "Beispielcode")
    r = auth_client.post(f"/api/study/files/{code['id']}/import")
    assert r.status_code == 409 and "PDF" in r.json()["detail"]

    # An unlinked course cannot add files.
    auth_client.patch(f"/api/study/courses/{course.id}", json={"subject_id": None})
    other = db_session.scalar(select(SyncedFile).where(SyncedFile.external_id == "8001"))
    other.document_id = None
    db_session.commit()
    r = auth_client.post(f"/api/study/files/{pdf['id']}/import")
    assert r.status_code == 409 and "subject" in r.json()["detail"]
