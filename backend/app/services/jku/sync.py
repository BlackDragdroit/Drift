"""Write what KUSSS and Moodle say into Drift's study tables.

One run = one login (or reused cookies) and a handful of reads. Each step parses first and only
then writes; a step that fails to parse is skipped and reported, the others still run. Re-runs
update rows in place (`source` + `external_id`). Nothing here touches learning progress.
"""

from __future__ import annotations

import difflib
import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.base import utcnow
from app.models.connection import ExternalAccount
from app.models.document import Document
from app.models.plan import Plan
from app.models.study import (
    Course,
    ExamOffer,
    Grade,
    Registration,
    Semester,
    StudyEvent,
    SyncedFile,
)
from app.models.subject import Subject
from app.services import connections
from app.services.jku import kusss, moodle
from app.services.jku.client import (
    KUSSS,
    JkuError,
    JkuSession,
    LoginRejected,
    SessionExpired,
    forget_session,
    open_session,
)
from app.services.jku.kusss import ParseError

log = logging.getLogger("app.jku")

EVENT_HISTORY = timedelta(days=60)


@dataclass
class SyncReport:
    counts: dict[str, int] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)
    news: list[tuple[str, str, str]] = field(default_factory=list)  # (title, body, url)

    def add(self, key: str, n: int = 1) -> None:
        self.counts[key] = self.counts.get(key, 0) + n


# --------------------------------------------------------------------------- matching


def _norm(s: str) -> str:
    s = s.lower()
    s = re.sub(r"\(.*?\)", " ", s)
    s = re.sub(r"\b(für|fuer|in|der|des|die|und|of|for|the|and)\b", " ", s)
    return re.sub(r"[^a-z0-9äöüß]+", " ", s).strip()


def guess_subject(title: str, subjects: list[Subject]) -> Subject | None:
    """The one subject whose name clearly matches the course title, else None."""
    t = _norm(title)
    scored = []
    for s in subjects:
        n = _norm(s.name)
        if not n:
            continue
        ratio = difflib.SequenceMatcher(None, t, n).ratio()
        if n == t or (len(n) >= 8 and (t.startswith(n) or n.startswith(t))):
            ratio = max(ratio, 0.95)
        scored.append((ratio, s))
    good = sorted((x for x in scored if x[0] >= 0.8), key=lambda x: -x[0])
    if not good or (len(good) > 1 and good[1][0] >= good[0][0] - 0.05):
        return None
    return good[0][1]


# --------------------------------------------------------------------------- steps


class Sync:
    def __init__(self, db: Session, account: ExternalAccount, session: JkuSession) -> None:
        self.db = db
        self.account = account
        self.user_id = account.user_id
        self.s = session
        self.report = SyncReport()
        self.notify = account.last_ok_at is not None  # no flood of news on the first run
        self.now = utcnow()
        self.registrations: list[kusss.ExamRegistration] | None = None

    # ---- helpers

    def _semester(self, code: str) -> Semester:
        sem = self.db.scalar(
            select(Semester).where(Semester.user_id == self.user_id, Semester.code == code)
        )
        if sem is None:
            sem = Semester(user_id=self.user_id, code=code, name=_semester_name(code))
            self.db.add(sem)
            self.db.flush()
        return sem

    def _courses_by_lva(self) -> dict[tuple[str, str], Course]:
        rows = self.db.scalars(
            select(Course).where(Course.user_id == self.user_id, Course.source == "kusss")
        )
        return {tuple(c.external_id.split(":", 1)[::-1]): c for c in rows}  # (lva, term)

    def step(self, name: str, fn: Callable[[], None]) -> None:
        try:
            fn()
            self.db.commit()
        except SessionExpired:
            self.db.rollback()
            raise
        except (ParseError, JkuError) as e:
            self.db.rollback()
            log.warning("JKU sync step %s failed: %s", name, e)
            self.report.problems.append(f"{name}: {e}")

    # ---- KUSSS: my courses

    def courses(self) -> None:
        term, found = kusss.parse_my_courses(self.s.kusss("listmystudentlvas.action"), KUSSS)
        sem = self._semester(term)
        subjects = list(
            self.db.scalars(
                select(Subject).where(Subject.user_id == self.user_id, Subject.archived.is_(False))
            )
        )
        existing = {
            c.external_id: c
            for c in self.db.scalars(
                select(Course).where(
                    Course.user_id == self.user_id,
                    Course.source == "kusss",
                    Course.semester_id == sem.id,
                )
            )
        }
        seen = set()
        for kc in found:
            ext = f"{term}:{kc.lva_number}"
            seen.add(ext)
            course = existing.get(ext)
            if course is None:
                course = Course(user_id=self.user_id, source="kusss", external_id=ext, title="")
                self.db.add(course)
                self.report.add("courses_new")
            course.semester_id = sem.id
            course.lva_number, course.title, course.kind = kc.lva_number, kc.title[:255], kc.kind
            course.ects, course.url, course.archived = kc.ects, kc.url, False
            if course.subject_id is None and not course.subject_locked:
                if match := guess_subject(kc.title, subjects):
                    course.subject_id = match.id
                    self.report.add("courses_linked")
        for ext, course in existing.items():
            if ext not in seen and not course.archived:
                course.archived = True  # no longer in "my courses" (e.g. de-registered)
        self.report.add("courses", len(found))

    # ---- KUSSS: calendar (timetable + exams)

    def calendar(self) -> None:
        url = kusss.calendar_url(self.s.kusss("ical-multi-form-sz.action"))
        if not url:
            raise ParseError(
                "No calendar subscription in KUSSS. Create one once under "
                "'Termin Export' (Kalenderabo), then sync again."
            )
        events = kusss.parse_calendar(self.s.kusss_calendar(url))
        courses = self._courses_by_lva()
        since = self.now - EVENT_HISTORY
        existing = {
            e.external_id: e
            for e in self.db.scalars(
                select(StudyEvent).where(
                    StudyEvent.user_id == self.user_id, StudyEvent.source == "kusss"
                )
            )
        }
        seen = set()
        for ev in events:
            if ev.starts_at < since:
                continue
            seen.add(ev.uid)
            row = existing.get(ev.uid)
            course = courses.get((ev.lva_number, ev.semester))
            if row is None:
                row = StudyEvent(
                    user_id=self.user_id, source="kusss", external_id=ev.uid, kind=ev.kind
                )
                self.db.add(row)
                if ev.kind == "exam":
                    self.report.add("exams_new")
                    if self.notify:
                        self.report.news.append(
                            (f"New exam date: {ev.title}", _when(ev.starts_at), "/study")
                        )
            elif ev.kind == "exam" and row.starts_at != ev.starts_at and self.notify:
                self.report.news.append((f"Exam moved: {ev.title}", _when(ev.starts_at), "/study"))
            row.kind, row.title, row.location, row.detail = (
                ev.kind,
                ev.title,
                ev.location,
                ev.detail,
            )
            row.starts_at, row.ends_at = ev.starts_at, ev.ends_at
            row.course_id = course.id if course else None
        # A future date that left the feed was cancelled.
        for uid, row in existing.items():
            if uid not in seen and row.starts_at >= self.now:
                self.db.delete(row)
                self.report.add("events_removed")
        self.report.add("events", len(seen))

    # ---- KUSSS: exam registrations

    def exam_registrations(self) -> None:
        regs = kusss.parse_exam_registrations(self.s.kusss("szexaminationlist.action"))
        self.registrations = regs
        courses = self._courses_by_lva()
        exams = list(
            self.db.scalars(
                select(StudyEvent).where(
                    StudyEvent.user_id == self.user_id,
                    StudyEvent.kind == "exam",
                    StudyEvent.source.in_(("kusss", "kusss-reg")),
                )
            )
        )
        registered_ids: set[int] = set()
        for reg in regs:
            course = courses.get((reg.lva_number, reg.semester))
            match = next(
                (
                    e
                    for e in exams
                    if _local_date(e.starts_at) == reg.on
                    and (
                        (course and e.course_id == course.id)
                        or reg.lva_number in e.detail
                        or _norm(reg.title) == _norm(e.title)
                    )
                ),
                None,
            )
            if match is None:  # registered, but the calendar does not list it (yet)
                ext = f"reg:{reg.lva_number}:{reg.on.isoformat()}"
                match = next((e for e in exams if e.external_id == ext), None)
                if match is None:
                    match = StudyEvent(
                        user_id=self.user_id, source="kusss-reg", external_id=ext, kind="exam"
                    )
                    self.db.add(match)
                    exams.append(match)
                start = reg.time.split("–")[0] if "–" in reg.time else "00:00"
                match.title, match.location = reg.title[:255], reg.location[:255]
                match.starts_at = kusss._vienna(reg.on.strftime("%d.%m.%Y"), start)
                match.course_id = course.id if course else None
            match.status = "registered"
            if reg.signoff_until:
                match.detail = _set_line(match.detail, "Sign-off until", _when(reg.signoff_until))
            self.db.flush()
            registered_ids.add(match.id)
            if course and course.subject_id:
                self.report.add("exam_dates_set", self._set_plan_exam(course, reg))
        for e in exams:
            if e.id not in registered_ids and e.status == "registered":
                e.status = ""
        self.report.add("exam_registrations", len(regs))

    def _set_plan_exam(self, course: Course, reg: kusss.ExamRegistration) -> int:
        """A registered exam sets the date on the subject's plans that have none (or a past one)."""
        today = date.today()
        n = 0
        for plan in self.db.scalars(select(Plan).where(Plan.subject_id == course.subject_id)):
            if plan.exam_date is None or (plan.exam_date < today <= reg.on):
                plan.exam_date = reg.on
                plan.exam_name = plan.exam_name or reg.title[:120]
                n += 1
        return n

    # ---- KUSSS: exam dates open (or opening) for registration

    def exam_offers(self) -> None:
        page, params = kusss.EXAM_SEARCH
        _token, offers = kusss.parse_exam_offers(self.s.kusss(page, params))
        apply_exam_offers(self, offers, self.registrations)

    # ---- KUSSS: grades

    def grades(self) -> None:
        found = kusss.parse_grades(self.s.kusss("gradeinfo.action"))
        courses = self._courses_by_lva()
        existing = {
            g.external_id: g
            for g in self.db.scalars(
                select(Grade).where(Grade.user_id == self.user_id, Grade.source == "kusss")
            )
        }
        for kg in found:
            row = existing.get(kg.external_id)
            if row is None:
                row = Grade(
                    user_id=self.user_id, source="kusss", external_id=kg.external_id, grade=""
                )
                self.db.add(row)
                self.report.add("grades_new")
                if self.notify:
                    self.report.news.append((f"New grade: {kg.title}", kg.grade, "/study"))
            course = courses.get((kg.lva_number, kg.semester))
            row.course_id = course.id if course else None
            row.title, row.lva_number, row.semester_code = (
                kg.title[:255],
                kg.lva_number,
                kg.semester,
            )
            row.grade, row.value, row.passed = kg.grade[:64], kg.value, kg.passed
            row.ects, row.graded_on, row.preliminary = kg.ects, kg.graded_on, kg.preliminary
        self.report.add("grades", len(found))

    # ---- Moodle: courses + events

    def moodle(self) -> None:
        now_ts = int(self.now.timestamp()) - 7 * 86400
        m_courses, m_actions, m_upcoming = self.s.moodle_ajax(
            moodle.COURSES_CALL,
            (
                moodle.ACTION_EVENTS_CALL[0],
                {**moodle.ACTION_EVENTS_CALL[1], "timesortfrom": now_ts},
            ),
            moodle.UPCOMING_CALL,
        )
        mcs = moodle.parse_courses(moodle.ajax_data(m_courses, "the course list"))
        actions = moodle.ajax_data(m_actions, "the deadlines")
        upcoming = moodle.ajax_data(m_upcoming, "the calendar")
        events = moodle.parse_events(actions, upcoming)
        self.report.add("moodle_events_seen", len((actions or {}).get("events") or []))
        by_lva = self._courses_by_lva()
        by_moodle: dict[int, Course] = {}
        for mc in mcs:
            for number in mc.lva_numbers:
                if course := by_lva.get((number, mc.semester)):
                    course.moodle_course_id = mc.id
                    by_moodle.setdefault(mc.id, course)
        self.report.add("moodle_courses", len(mcs))

        existing = {
            e.external_id: e
            for e in self.db.scalars(
                select(StudyEvent).where(
                    StudyEvent.user_id == self.user_id, StudyEvent.source == "moodle"
                )
            )
        }
        seen = set()
        for ev in events:
            ext = str(ev.id)
            seen.add(ext)
            row = existing.get(ext)
            if row is None:
                row = StudyEvent(user_id=self.user_id, source="moodle", external_id=ext, kind="")
                self.db.add(row)
                if ev.kind == "deadline":
                    self.report.add("deadlines_new")
                    if self.notify:
                        self.report.news.append(
                            (f"New deadline: {ev.title}", _when(ev.starts_at), "/study")
                        )
            course = by_moodle.get(ev.course_id or 0)
            row.kind, row.title, row.url, row.detail = ev.kind, ev.title, ev.url, ev.detail
            row.starts_at, row.ends_at, row.done = ev.starts_at, ev.ends_at, False
            row.course_id = course.id if course else None
        # Moodle drops an action event once it is done (submitted / attempted).
        for ext, row in existing.items():
            if ext not in seen and row.starts_at >= self.now and row.kind == "deadline":
                row.done = True
        self.report.add("deadlines", sum(1 for e in events if e.kind == "deadline"))

    # ---- Moodle: files of linked courses

    def files(self) -> None:
        """List the files of every Moodle course (names, sections, links). Nothing is downloaded:
        a file becomes a document only when the learner adds it (`import_file`)."""
        courses = list(
            self.db.scalars(
                select(Course).where(
                    Course.user_id == self.user_id,
                    Course.archived.is_(False),
                    Course.moodle_course_id.is_not(None),
                )
            )
        )
        existing = {
            f.external_id: f
            for f in self.db.scalars(
                select(SyncedFile).where(
                    SyncedFile.user_id == self.user_id, SyncedFile.source == "moodle"
                )
            )
        }
        seen: set[str] = set()
        new_by_course: dict[int, int] = {}
        done_moodle: set[int] = set()
        for course in courses:
            if course.moodle_course_id in done_moodle:
                # Combined Moodle course (VL + UE): its files belong to the first course row.
                continue
            done_moodle.add(course.moodle_course_id)
            (answer,) = self.s.moodle_ajax(
                ("core_courseformat_get_state", {"courseid": course.moodle_course_id})
            )
            raw = moodle.ajax_data(answer, "the course contents")
            for f in moodle.parse_course_files(json.loads(raw) if isinstance(raw, str) else raw):
                ext = str(f.cm_id)
                seen.add(ext)
                row = existing.get(ext)
                if row is None:
                    row = SyncedFile(
                        user_id=self.user_id, source="moodle", external_id=ext, outcome="listed"
                    )
                    self.db.add(row)
                    existing[ext] = row
                    new_by_course[course.id] = new_by_course.get(course.id, 0) + 1
                row.course_id, row.name, row.url = course.id, f.name[:255], f.url
                row.section = f.section[:255]
        for ext, row in existing.items():
            if (
                ext not in seen
                and row.document_id is None
                and row.course_id in {c.id for c in courses}
            ):
                self.db.delete(row)  # gone from Moodle (and never added to Drift)
        self.report.add("files", len(seen))
        if new_by_course:
            self.report.add("files_new", sum(new_by_course.values()))
        if self.notify:
            for course_id, n in new_by_course.items():
                course = self.db.get(Course, course_id)
                self.report.news.append(
                    (
                        f"{n} new file{'s' if n > 1 else ''} in {course.title if course else 'Moodle'}",
                        "On Moodle. Add it to your documents from the Studies page.",
                        "/study",
                    )
                )


def _store_pdf(
    db: Session, subject_id: int, title: str, filename: str, data: bytes
) -> tuple[str, int | None]:
    from app.services import pdf as pdfsvc

    if not data.startswith(b"%PDF"):
        return "not_pdf", None
    abs_path, rel_path = pdfsvc.store_upload(subject_id, filename, data)
    try:
        info = pdfsvc.inspect_pdf(abs_path)
    except Exception:  # noqa: BLE001 - a broken PDF is skipped, not fatal
        return "unavailable", None
    existing = db.scalar(
        select(Document).where(Document.subject_id == subject_id, Document.sha256 == info.sha256)
    )
    if existing:
        return "duplicate", existing.id
    title = title.strip() or filename.rsplit(".", 1)[0]
    doc = Document(
        subject_id=subject_id,
        filename=filename[:255],
        title=title[:255],
        path=rel_path,
        sha256=info.sha256,
        size_bytes=info.size_bytes,
        page_count=info.page_count,
        has_text_layer=info.has_text_layer,
    )
    db.add(doc)
    db.flush()
    return "imported", doc.id


# --------------------------------------------------------------------------- small helpers


def _semester_name(code: str) -> str:
    m = re.fullmatch(r"(\d{4})([WS])", code)
    if not m:
        return code
    year = int(m.group(1))
    return f"Winter {year}/{str(year + 1)[2:]}" if m.group(2) == "W" else f"Summer {year}"


def _local_date(dt: datetime) -> date:
    from datetime import UTC

    return dt.replace(tzinfo=UTC).astimezone(kusss.VIENNA).date()


def _when(dt: datetime) -> str:
    from datetime import UTC

    return dt.replace(tzinfo=UTC).astimezone(kusss.VIENNA).strftime("%a %d.%m.%Y %H:%M")


def _set_line(text: str, label: str, value: str) -> str:
    lines = [ln for ln in (text or "").splitlines() if not ln.startswith(f"{label}:")]
    return "\n".join([*lines, f"{label}: {value}"]).strip()


# --------------------------------------------------------------------------- on-demand import


class FileImportError(RuntimeError):
    """The file could not be added; the message is safe to show."""


def import_file(db: Session, user_id: int, file_id: int) -> SyncedFile:
    """Download one listed Moodle file and add it to the linked subject's documents."""
    row = db.get(SyncedFile, file_id)
    if row is None or row.user_id != user_id:
        raise LookupError("No such file.")
    course = db.get(Course, row.course_id) if row.course_id else None
    if course is None or course.subject_id is None:
        raise FileImportError("Link the course to a subject first.")
    if row.document_id and db.get(Document, row.document_id):
        return row
    account = db.scalar(
        select(ExternalAccount).where(
            ExternalAccount.user_id == user_id, ExternalAccount.provider == "jku"
        )
    )
    if account is None:
        raise FileImportError("No JKU account connected.")
    username, password = connections.credentials(account)
    max_bytes = get_settings().max_upload_mb * 1024 * 1024
    outcome, filename, data = "unavailable", "", b""
    for attempt in (1, 2):
        session = open_session(account.id, username, password, fresh=attempt == 2)
        try:
            outcome, filename, data = session.moodle_pdf(row.url, max_bytes)
            break
        except SessionExpired:
            forget_session(account.id)
        finally:
            session.close()
    password = ""
    messages = {
        "not_pdf": "Only PDF files can be added to documents. Open it on Moodle instead.",
        "too_large": "The file is larger than the upload limit.",
        "unavailable": "Moodle did not hand out the file. Open it on Moodle instead.",
    }
    if outcome != "ok":
        if outcome in ("not_pdf", "too_large"):
            row.outcome = outcome
            db.commit()
        raise FileImportError(messages.get(outcome, "The file could not be added."))
    outcome, doc_id = _store_pdf(db, course.subject_id, row.name, filename, data)
    if doc_id is None:
        row.outcome = outcome
        db.commit()
        raise FileImportError(messages.get(outcome, "The file is not a readable PDF."))
    row.outcome, row.document_id = outcome, doc_id
    db.commit()
    db.refresh(row)
    return row


# --------------------------------------------------------------------------- exam offers


def is_registered(offer: kusss.ExamOffer | ExamOffer, regs: list[kusss.ExamRegistration]) -> bool:
    on = offer.on if isinstance(offer, kusss.ExamOffer) else _local_date(offer.starts_at)
    return any(r.lva_number == offer.lva_number and r.on == on for r in regs)


def apply_exam_offers(
    sync: Sync, offers: list[kusss.ExamOffer], regs: list[kusss.ExamRegistration] | None
) -> None:
    """Upsert the exam dates KUSSS lists; drop the ones it stopped listing (keeping a date
    with an armed auto-registration until it is over)."""
    db, user_id = sync.db, sync.user_id
    courses = sync._courses_by_lva()
    existing = {o.key: o for o in db.scalars(select(ExamOffer).where(ExamOffer.user_id == user_id))}
    seen: set[str] = set()
    for o in offers:
        if o.key in seen:
            continue
        seen.add(o.key)
        row = existing.get(o.key)
        was_open = bool(row and row.exam_id)
        if row is None:
            row = ExamOffer(user_id=user_id, key=o.key)
            db.add(row)
            sync.report.add("exam_offers_new")
        course = courses.get((o.lva_number, o.semester))
        row.course_id = course.id if course else row.course_id
        row.exam_id = o.exam_id or ""
        row.title, row.lva_number, row.semester = o.title[:255], o.lva_number, o.semester
        row.starts_at, row.ends_at, row.location = o.starts_at, o.ends_at, o.location[:255]
        row.note = o.note
        row.skz, row.skz_label = o.skz or "", o.skz_label[:64]
        row.capacity, row.registered_count = o.capacity, o.registered_count
        row.signoff_until, row.window_start, row.window_end = (
            o.signoff_until,
            o.window_start,
            o.window_end,
        )
        if regs is not None:
            row.registered = is_registered(o, regs)
        row.last_seen_at = sync.now
        if o.exam_id and not was_open and not row.registered and sync.notify and course:
            sync.report.news.append(
                (
                    f"Registration open: {o.title}",
                    f"{o.on.strftime('%d.%m.%Y')} {o.time_from} {o.location}".strip(),
                    "/study",
                )
            )
    armed = {
        r.target_external_id
        for r in db.scalars(
            select(Registration).where(
                Registration.user_id == user_id,
                Registration.kind == "exam",
                Registration.mode == "auto",
                Registration.status == "planned",
            )
        )
    }
    for key, row in existing.items():
        if key not in seen and not (key in armed and row.starts_at > sync.now):
            db.delete(row)
            sync.report.add("exam_offers_removed")
    sync.report.add("exam_offers", len(seen))


# --------------------------------------------------------------------------- entry points

STEPS = (
    "courses",
    "calendar",
    "exam_registrations",
    "exam_offers",
    "grades",
    "moodle",
    "files",
)


def run_for_account(
    db: Session, account: ExternalAccount, *, opener: Callable[..., JkuSession] | None = None
) -> SyncReport:
    """Sync one account. Raises LoginRejected (and marks the account) on a wrong password."""
    username, password = connections.credentials(account)
    for attempt in (1, 2):
        try:
            session = (opener or open_session)(account.id, username, password, fresh=attempt == 2)
        except LoginRejected as e:
            password = ""
            forget_session(account.id)
            account.status, account.last_error = "error", str(e)
            db.commit()
            raise
        sync = Sync(db, account, session)
        try:
            for name in STEPS:
                sync.step(name, getattr(sync, name))
            break
        except SessionExpired:
            forget_session(account.id)
            if attempt == 2:
                raise JkuError("The JKU session ended right after logging in.") from None
        finally:
            session.close()
    password = ""
    report = sync.report
    account.status = "ok" if not report.problems else "warning"
    account.last_error = "\n".join(report.problems)[:2000]
    account.last_ok_at = utcnow()
    db.commit()
    if report.news:
        _send_news(db, account.user_id, report.news)
    return report


def _send_news(db: Session, user_id: int, news: list[tuple[str, str, str]]) -> None:
    from app.services import push

    try:
        if len(news) > 3:
            push.notify(db, user_id, f"{len(news)} updates from JKU", news[0][0], "/study", "jku")
        else:
            for title, body, url in news:
                push.notify(db, user_id, title, body, url)
    except Exception:  # noqa: BLE001 - a push failure never fails the sync
        log.exception("Sending JKU news failed")


def task(db: Session) -> dict[str, Any]:
    """Scheduler task: sync every connected JKU account."""
    from app.services.scheduler import SkipRun

    accounts = list(db.scalars(select(ExternalAccount).where(ExternalAccount.provider == "jku")))
    if not accounts:
        raise SkipRun("No JKU account connected.")
    runnable = [a for a in accounts if not a.last_error.startswith("JKU rejected")]
    if not runnable:
        raise SkipRun("The saved JKU password was rejected; enter it again in Settings.")
    totals: dict[str, Any] = {}
    problems: list[str] = []
    for account in runnable:
        report = run_for_account(db, account)
        for k, v in report.counts.items():
            totals[k] = totals.get(k, 0) + v
        problems += report.problems
    if problems:
        totals["problems"] = problems
    return totals
