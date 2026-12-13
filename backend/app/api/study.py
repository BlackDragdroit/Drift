"""The degree around the learning: courses, dates and grades synced from JKU."""

from datetime import timedelta

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select

from app.core.crypto import credentials_available
from app.core.deps import DB, CurrentUser
from app.models.base import utcnow
from app.models.connection import SyncRun
from app.models.study import Course, StudyEvent
from app.schemas.api import (
    CourseFileOut,
    CourseLinkIn,
    CourseOut,
    GradesOut,
    StudyEventOut,
    StudyEventPatch,
    StudyStatusOut,
    SyncRunOut,
)
from app.services import connections, study
from app.services.jku import sync as jku_sync
from app.services.jku.client import JkuError
from app.services.scheduler import scheduler

router = APIRouter(prefix="/study", tags=["study"])


@router.get("/status", response_model=StudyStatusOut)
def get_status(db: DB, user: CurrentUser) -> StudyStatusOut:
    account = connections.get_account(db, user, "jku")
    last = db.scalar(
        select(SyncRun)
        .where(SyncRun.task == study.TASK)
        .order_by(SyncRun.started_at.desc())
        .limit(1)
    )
    return StudyStatusOut(
        available=credentials_available(),
        connected=account is not None,
        account_status=account.status if account else None,
        problems=[p for p in (account.last_error if account else "").splitlines() if p],
        last_ok_at=account.last_ok_at if account else None,
        running=scheduler.is_running(study.TASK),
        last_run=SyncRunOut.model_validate(last) if last else None,
    )


@router.get("/courses", response_model=list[CourseOut])
def list_courses(
    db: DB, user: CurrentUser, include_archived: bool = False, subject_id: int | None = None
) -> list[CourseOut]:
    return study.list_courses(db, user, include_archived=include_archived, subject_id=subject_id)


@router.patch("/courses/{course_id}", response_model=CourseOut)
def link_course(course_id: int, body: CourseLinkIn, db: DB, user: CurrentUser) -> CourseOut:
    try:
        course = study.link_course(db, user, course_id, body.subject_id)
    except LookupError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(e)) from e
    return study.course_out(db, course)


@router.get("/courses/{course_id}/files", response_model=list[CourseFileOut])
def list_files(course_id: int, db: DB, user: CurrentUser) -> list[CourseFileOut]:
    return [
        CourseFileOut.model_validate(f, from_attributes=True)
        for f in study.list_files(db, user, course_id)
    ]


@router.post("/files/{file_id}/import", response_model=CourseFileOut)
def import_file(file_id: int, db: DB, user: CurrentUser) -> CourseFileOut:
    """Download the file from Moodle and add it to the linked subject's documents."""
    try:
        row = jku_sync.import_file(db, user.id, file_id)
    except LookupError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(e)) from e
    except (jku_sync.FileImportError, JkuError) as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
    return CourseFileOut.model_validate(row, from_attributes=True)


@router.get("/events", response_model=list[StudyEventOut])
def list_events(
    db: DB,
    user: CurrentUser,
    days: int = Query(30, ge=1, le=400),
    past_days: int = Query(0, ge=0, le=60),
    include_lectures: bool = False,
    include_done: bool = False,
    subject_id: int | None = None,
) -> list[StudyEventOut]:
    now = utcnow()
    return study.list_events(
        db,
        user,
        start=now - timedelta(days=past_days, hours=2),
        end=now + timedelta(days=days),
        include_lectures=include_lectures,
        include_done=include_done,
        subject_id=subject_id,
    )


@router.patch("/events/{event_id}", response_model=StudyEventOut)
def patch_event(event_id: int, body: StudyEventPatch, db: DB, user: CurrentUser) -> StudyEventOut:
    event = db.get(StudyEvent, event_id)
    if event is None or event.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such event.")
    event.done = body.done
    db.commit()
    course = db.get(Course, event.course_id) if event.course_id else None
    return study.event_out(event, course)


@router.get("/grades", response_model=GradesOut)
def get_grades(db: DB, user: CurrentUser) -> GradesOut:
    return study.grades_overview(db, user)
