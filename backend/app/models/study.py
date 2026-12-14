"""The degree around the learning: semesters, courses (LVAs), dated events, grades, registrations.

Rows synced from Moodle/KUSSS carry ``source`` + ``external_id`` so a re-sync updates instead of
duplicating. None of this touches learning progress (`node_progress`, `notes`, `attempts`).
"""

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.models.base import TimestampMixin


class Semester(TimestampMixin, Base):
    __tablename__ = "semesters"
    __table_args__ = (UniqueConstraint("user_id", "code", name="uq_semester_code"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(16), nullable=False)  # e.g. 2026W
    name: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    starts_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    ends_on: Mapped[date | None] = mapped_column(Date, nullable=True)


class Course(TimestampMixin, Base):
    """A course (LVA) in a semester, optionally linked to the Drift subject it is learned in."""

    __tablename__ = "courses"
    __table_args__ = (UniqueConstraint("user_id", "source", "external_id", name="uq_course_ext"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    semester_id: Mapped[int | None] = mapped_column(
        ForeignKey("semesters.id", ondelete="SET NULL"), nullable=True, index=True
    )
    subject_id: Mapped[int | None] = mapped_column(
        ForeignKey("subjects.id", ondelete="SET NULL"), nullable=True, index=True
    )
    lva_number: Mapped[str] = mapped_column(String(32), default="", nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), default="", nullable=False)  # VL, UE, KS, ...
    ects: Mapped[float | None] = mapped_column(Float, nullable=True)
    url: Mapped[str] = mapped_column(Text, default="", nullable=False)
    moodle_course_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source: Mapped[str] = mapped_column(String(16), default="manual", nullable=False)
    external_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # The learner chose the subject link (or chose none); the sync no longer guesses it.
    subject_locked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    semester: Mapped[Semester | None] = relationship()


class StudyEvent(TimestampMixin, Base):
    """Anything with a date: lecture slot, exam, deadline (assignment, quiz), other."""

    __tablename__ = "study_events"
    __table_args__ = (
        UniqueConstraint("user_id", "source", "external_id", name="uq_study_event_ext"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    course_id: Mapped[int | None] = mapped_column(
        ForeignKey("courses.id", ondelete="SET NULL"), nullable=True, index=True
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)  # lecture|exam|deadline|other
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    location: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    url: Mapped[str] = mapped_column(Text, default="", nullable=False)
    detail: Mapped[str] = mapped_column(Text, default="", nullable=False)
    done: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # "registered" for an exam the learner is signed up for in KUSSS.
    status: Mapped[str] = mapped_column(String(16), default="", nullable=False)
    source: Mapped[str] = mapped_column(String(16), default="manual", nullable=False)
    external_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)


class Grade(TimestampMixin, Base):
    __tablename__ = "grades"
    __table_args__ = (UniqueConstraint("user_id", "source", "external_id", name="uq_grade_ext"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    course_id: Mapped[int | None] = mapped_column(
        ForeignKey("courses.id", ondelete="SET NULL"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    lva_number: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    semester_code: Mapped[str] = mapped_column(String(16), default="", nullable=False)
    # As KUSSS prints it: "1".."5", "mit Erfolg teilgenommen", ...; `value` is the numeric grade.
    grade: Mapped[str] = mapped_column(String(64), nullable=False)
    value: Mapped[float | None] = mapped_column(Float, nullable=True)
    ects: Mapped[float | None] = mapped_column(Float, nullable=True)
    graded_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    passed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    preliminary: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    source: Mapped[str] = mapped_column(String(16), default="manual", nullable=False)
    external_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)


class SyncedFile(TimestampMixin, Base):
    """A file in a Moodle course, listed by the sync; `document_id` once the learner added it."""

    __tablename__ = "synced_files"
    __table_args__ = (
        UniqueConstraint("user_id", "source", "external_id", name="uq_synced_file_ext"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    course_id: Mapped[int | None] = mapped_column(
        ForeignKey("courses.id", ondelete="SET NULL"), nullable=True, index=True
    )
    document_id: Mapped[int | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    url: Mapped[str] = mapped_column(Text, default="", nullable=False)
    section: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    # listed | imported | duplicate (already a document) | not_pdf | too_large
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    source: Mapped[str] = mapped_column(String(16), default="moodle", nullable=False)
    external_id: Mapped[str] = mapped_column(String(128), nullable=False)


class ExamOffer(TimestampMixin, Base):
    """An exam date KUSSS lists for one of the student's courses, with its registration window.

    `key` (course, term, date, time) is the identity; `exam_id` appears only while registration
    is open. `registered` mirrors KUSSS's own list of registrations.
    """

    __tablename__ = "exam_offers"
    __table_args__ = (UniqueConstraint("user_id", "key", name="uq_exam_offer_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    course_id: Mapped[int | None] = mapped_column(
        ForeignKey("courses.id", ondelete="SET NULL"), nullable=True, index=True
    )
    key: Mapped[str] = mapped_column(String(96), nullable=False)
    exam_id: Mapped[str] = mapped_column(String(16), default="", nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    lva_number: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    semester: Mapped[str] = mapped_column(String(16), default="", nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)  # naive UTC
    ends_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    location: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    skz: Mapped[str] = mapped_column(String(16), default="", nullable=False)
    skz_label: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    capacity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    registered_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    signoff_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    window_start: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    window_end: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    registered: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="0", nullable=False
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Registration(TimestampMixin, Base):
    """A wish to be registered for an exam or course in KUSSS, and what happened to it.

    ``mode`` "confirm" waits for a click; "auto" submits by itself when registration opens.
    Drift never deregisters on its own.
    """

    __tablename__ = "registrations"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    course_id: Mapped[int | None] = mapped_column(
        ForeignKey("courses.id", ondelete="SET NULL"), nullable=True, index=True
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)  # exam | course
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    target_external_id: Mapped[str] = mapped_column(String(128), nullable=False)
    slot_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    opens_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    closes_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    mode: Mapped[str] = mapped_column(String(16), default="confirm", nullable=False)
    # planned | open | submitting | registered | waitlisted | failed | cancelled
    status: Mapped[str] = mapped_column(String(16), default="planned", nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    log: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    note: Mapped[str] = mapped_column(Text, default="", nullable=False)
