"""Read side of the study hub: courses, dates and grades as the API shows them."""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.base import utcnow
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
from app.models.user import User
from app.schemas.api import (
    CourseOut,
    ExamOfferOut,
    GradeOut,
    GradesOut,
    SemesterSummaryOut,
    StudyEventOut,
)
from app.services.jku.sync import _semester_name

TASK = "jku_sync"
MOODLE_COURSE = "https://moodle.jku.at/course/view.php?id={}"


def event_out(e: StudyEvent, course: Course | None) -> StudyEventOut:
    return StudyEventOut(
        id=e.id,
        kind=e.kind,
        title=e.title,
        starts_at=e.starts_at,
        ends_at=e.ends_at,
        location=e.location,
        url=e.url,
        detail=e.detail,
        done=e.done,
        status=e.status,
        source=e.source,
        course_id=course.id if course else None,
        course_title=course.title if course else None,
        lva_number=course.lva_number if course else None,
        subject_id=course.subject_id if course else None,
    )


def course_out(
    db: Session, c: Course, next_event: StudyEvent | None = None, file_count: int | None = None
) -> CourseOut:
    subject = db.get(Subject, c.subject_id) if c.subject_id else None
    sem = db.get(Semester, c.semester_id) if c.semester_id else None
    return CourseOut(
        id=c.id,
        lva_number=c.lva_number,
        title=c.title,
        kind=c.kind,
        ects=c.ects,
        semester_code=sem.code if sem else None,
        subject_id=c.subject_id,
        subject_name=subject.name if subject else None,
        subject_locked=c.subject_locked,
        url=c.url,
        moodle_url=MOODLE_COURSE.format(c.moodle_course_id) if c.moodle_course_id else None,
        archived=c.archived,
        file_count=file_count
        if file_count is not None
        else db.scalar(select(func.count()).where(SyncedFile.course_id == c.id)) or 0,
        next_event=event_out(next_event, c) if next_event else None,
    )


def list_courses(
    db: Session, user: User, *, include_archived: bool = False, subject_id: int | None = None
) -> list[CourseOut]:
    stmt = select(Course).where(Course.user_id == user.id)
    if not include_archived:
        stmt = stmt.where(Course.archived.is_(False))
    if subject_id is not None:
        stmt = stmt.where(Course.subject_id == subject_id)
    courses = list(db.scalars(stmt.order_by(Course.title, Course.kind)))
    now = utcnow()
    upcoming: dict[int, StudyEvent] = {}
    if courses:
        for e in db.scalars(
            select(StudyEvent)
            .where(
                StudyEvent.course_id.in_([c.id for c in courses]),
                StudyEvent.starts_at >= now,
                StudyEvent.done.is_(False),
            )
            .order_by(StudyEvent.starts_at)
        ):
            upcoming.setdefault(e.course_id or 0, e)
    counts = dict(
        db.execute(
            select(SyncedFile.course_id, func.count())
            .where(SyncedFile.user_id == user.id)
            .group_by(SyncedFile.course_id)
        ).all()
    )
    return [course_out(db, c, upcoming.get(c.id), counts.get(c.id, 0)) for c in courses]


def list_files(db: Session, user: User, course_id: int) -> list[SyncedFile]:
    return list(
        db.scalars(
            select(SyncedFile)
            .where(SyncedFile.user_id == user.id, SyncedFile.course_id == course_id)
            .order_by(SyncedFile.id)
        )
    )


def link_course(db: Session, user: User, course_id: int, subject_id: int | None) -> Course:
    course = db.get(Course, course_id)
    if course is None or course.user_id != user.id:
        raise LookupError("No such course.")
    if subject_id is not None:
        subject = db.get(Subject, subject_id)
        if subject is None or subject.user_id != user.id:
            raise LookupError("No such subject.")
    course.subject_id, course.subject_locked = subject_id, True
    db.commit()
    db.refresh(course)
    return course


def list_events(
    db: Session,
    user: User,
    *,
    start: datetime,
    end: datetime,
    include_lectures: bool,
    include_done: bool,
    subject_id: int | None,
) -> list[StudyEventOut]:
    stmt = (
        select(StudyEvent, Course)
        .outerjoin(Course, Course.id == StudyEvent.course_id)
        .where(
            StudyEvent.user_id == user.id,
            or_(StudyEvent.starts_at >= start, StudyEvent.ends_at >= start),
            StudyEvent.starts_at <= end,
        )
        .order_by(StudyEvent.starts_at)
    )
    if not include_lectures:
        stmt = stmt.where(StudyEvent.kind != "lecture")
    if not include_done:
        stmt = stmt.where(StudyEvent.done.is_(False))
    if subject_id is not None:
        stmt = stmt.where(Course.subject_id == subject_id)
    return [event_out(e, c) for e, c in db.execute(stmt)]


def _weighted(grades: list[Grade]) -> float | None:
    rows = [(g.value, g.ects) for g in grades if g.value is not None and g.ects]
    total = sum(e for _, e in rows)
    return round(sum(v * e for v, e in rows) / total, 2) if total else None


def grades_overview(db: Session, user: User) -> GradesOut:
    rows = db.execute(
        select(Grade, Course.subject_id)
        .outerjoin(Course, Course.id == Grade.course_id)
        .where(Grade.user_id == user.id)
        .order_by(Grade.graded_on.desc())
    ).all()
    counted = [g for g, _ in rows if g.passed and not g.preliminary]
    by_sem: dict[str, list[Grade]] = {}
    for g in counted:
        by_sem.setdefault(g.semester_code or "?", []).append(g)
    semesters = [
        SemesterSummaryOut(
            code=code,
            name=_semester_name(code),
            ects=round(sum(g.ects or 0 for g in gs), 2),
            average=_weighted(gs),
            count=len(gs),
        )
        for code, gs in sorted(by_sem.items(), reverse=True)
    ]
    return GradesOut(
        grades=[
            GradeOut(
                id=g.id,
                title=g.title,
                lva_number=g.lva_number,
                semester_code=g.semester_code,
                grade=g.grade,
                value=g.value,
                passed=g.passed,
                preliminary=g.preliminary,
                ects=g.ects,
                graded_on=g.graded_on,
                subject_id=sid,
            )
            for g, sid in rows
        ],
        ects_passed=round(sum(g.ects or 0 for g in counted), 2),
        average=_weighted(counted),
        semesters=semesters,
    )


# --------------------------------------------------------------------------- exam registration


def offer_out(db: Session, offer: ExamOffer) -> ExamOfferOut:
    now = utcnow()
    if offer.registered:
        state = "registered"
    elif offer.exam_id:
        full = offer.capacity is not None and (offer.registered_count or 0) >= offer.capacity
        state = "full" if full else "open"
    elif offer.window_start and offer.window_start > now:
        state = "upcoming"
    else:
        state = "closed"
    reg = db.scalar(
        select(Registration).where(
            Registration.user_id == offer.user_id,
            Registration.kind == "exam",
            Registration.target_external_id == offer.key,
        )
    )
    last = (reg.log or [])[-1] if reg and reg.log else None
    course = db.get(Course, offer.course_id) if offer.course_id else None
    return ExamOfferOut(
        id=offer.id,
        key=offer.key,
        course_id=offer.course_id,
        subject_id=course.subject_id if course else None,
        title=offer.title,
        lva_number=offer.lva_number,
        semester=offer.semester,
        starts_at=offer.starts_at,
        ends_at=offer.ends_at,
        location=offer.location,
        note=offer.note,
        skz_label=offer.skz_label,
        capacity=offer.capacity,
        registered_count=offer.registered_count,
        signoff_until=offer.signoff_until,
        window_start=offer.window_start,
        window_end=offer.window_end,
        state=state,
        auto=bool(reg and reg.mode == "auto"),
        auto_status=reg.status if reg and reg.mode == "auto" else None,
        last_message=last.get("message") if last else None,
        last_ok=last.get("ok") if last else None,
        last_at=datetime.fromisoformat(last["at"]) if last and last.get("at") else None,
    )


def list_offers(db: Session, user: User) -> list[ExamOfferOut]:
    rows = db.scalars(
        select(ExamOffer)
        .where(ExamOffer.user_id == user.id, ExamOffer.starts_at >= utcnow() - timedelta(hours=12))
        .order_by(ExamOffer.starts_at, ExamOffer.title)
    )
    return [offer_out(db, o) for o in rows]


# --------------------------------------------------------------------------- subjects from courses

# Same order as the subject dialog's palette (frontend/src/features/subjects/SubjectDialog.tsx).
PALETTE = (
    "#0ea5e9", "#10b981", "#f59e0b", "#ef4444", "#ec4899", "#14b8a6",
    "#f97316", "#84cc16", "#64748b", "#4f46e5", "#8b5cf6", "#a855f7",
)  # fmt: skip


def subjects_from_courses(db: Session, user: User, course_ids: list[int] | None) -> tuple[int, int]:
    """Create one subject per course title (VL and UE of the same name share one) and link the
    courses to it; a subject with that name already there is reused. Returns (created, linked).

    Without `course_ids`: every unlinked course of the current semester.
    """
    from app.api.subjects import create_subject

    stmt = select(Course).where(
        Course.user_id == user.id, Course.archived.is_(False), Course.subject_id.is_(None)
    )
    if course_ids is not None:
        stmt = stmt.where(Course.id.in_(course_ids))
    courses = list(db.scalars(stmt.order_by(Course.title)))
    if course_ids is None:
        current = _current_semester_id(db, user)
        courses = [c for c in courses if c.semester_id == current]
    if course_ids is not None and len(courses) != len(set(course_ids)):
        raise LookupError("Some courses do not exist or are already linked.")
    subjects = {
        s.name.strip().casefold(): s
        for s in db.scalars(
            select(Subject).where(Subject.user_id == user.id, Subject.archived.is_(False))
        )
    }
    used = {s.color for s in subjects.values()}
    created = linked = 0
    for course in courses:
        name = course.title.strip()
        subject = subjects.get(name.casefold())
        if subject is None:
            color = next((c for c in PALETTE if c not in used), PALETTE[len(used) % len(PALETTE)])
            used.add(color)
            subject = create_subject(db, user.id, name, color, description=course.lva_number)
            subjects[name.casefold()] = subject
            created += 1
        course.subject_id, course.subject_locked = subject.id, True
        linked += 1
    db.commit()
    return created, linked


def _current_semester_id(db: Session, user: User) -> int | None:
    sem = db.scalar(
        select(Semester).where(Semester.user_id == user.id).order_by(Semester.code.desc()).limit(1)
    )
    return sem.id if sem else None
