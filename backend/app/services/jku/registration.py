"""Exam registration in KUSSS: on a click (confirm mode) or when registration opens (auto mode).

Rules (docs/decisions.md, 2026-12-13): only the exact exam date the learner picked (course, term,
date, time), checked against a freshly read page right before sending; never a "closest" date,
never signing off. Every attempt is recorded on the `Registration` row with KUSSS's answer.
A test run does everything except sending the form.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.base import utcnow
from app.models.connection import ExternalAccount
from app.models.study import ExamOffer, Registration
from app.services import connections
from app.services.jku import kusss
from app.services.jku.client import (
    JkuError,
    JkuSession,
    LoginRejected,
    SessionExpired,
    forget_session,
    open_session,
)
from app.services.jku.sync import is_registered

log = logging.getLogger("app.jku")

LEAD = timedelta(minutes=2)  # start polling this long before the window opens
POLL_FOR = timedelta(minutes=15)  # give up when it has not opened this long after
POLL_SECONDS = 10.0
MAX_SUBMITS = 3
_sleep: Callable[[float], None] = time.sleep


class RegistrationError(Exception):
    """A registration did not happen; the message is safe to show."""


class NotOpen(RegistrationError):
    pass


def _account(db: Session, user_id: int) -> ExternalAccount:
    account = db.scalar(
        select(ExternalAccount).where(
            ExternalAccount.user_id == user_id, ExternalAccount.provider == "jku"
        )
    )
    if account is None:
        raise RegistrationError("No JKU account is connected.")
    return account


def registration_for(db: Session, offer: ExamOffer) -> Registration:
    reg = db.scalar(
        select(Registration).where(
            Registration.user_id == offer.user_id,
            Registration.kind == "exam",
            Registration.target_external_id == offer.key,
        )
    )
    if reg is None:
        reg = Registration(
            user_id=offer.user_id, kind="exam", target_external_id=offer.key, log=[], attempts=0
        )
        db.add(reg)
    reg.course_id, reg.title = offer.course_id, offer.title
    reg.slot_at, reg.opens_at, reg.closes_at = offer.starts_at, offer.window_start, offer.window_end
    return reg


def _log(reg: Registration, trigger: str, dry_run: bool, ok: bool, message: str, answer: str = ""):
    entry = {
        "at": utcnow().isoformat(timespec="seconds"),
        "trigger": trigger,
        "dry_run": dry_run,
        "ok": ok,
        "message": message,
    }
    if answer:
        entry["kusss"] = answer
    reg.log = [*(reg.log or []), entry][-30:]  # new list: JSON columns track assignment


def _with_session(
    db: Session, account: ExternalAccount, fn: Callable[[JkuSession], Any], opener: Callable | None
) -> Any:
    username, password = connections.credentials(account)
    for attempt in (1, 2):
        try:
            session = (opener or open_session)(account.id, username, password, fresh=attempt == 2)
        except LoginRejected as e:
            forget_session(account.id)
            account.status, account.last_error = "error", str(e)
            db.commit()
            raise RegistrationError(str(e)) from e
        try:
            return fn(session)
        except SessionExpired:
            forget_session(account.id)
            if attempt == 2:
                raise RegistrationError("The JKU session ended right after logging in.") from None
        finally:
            session.close()
    raise AssertionError("unreachable")


def register_exam(
    db: Session,
    user_id: int,
    offer_id: int,
    *,
    expected_key: str,
    dry_run: bool,
    trigger: str = "manual",
    opener: Callable | None = None,
) -> Registration:
    """Register for exactly this exam date (or, with `dry_run`, check everything but send nothing).

    Raises `RegistrationError` (`NotOpen` while the window is closed) with a message to show.
    """
    offer = db.get(ExamOffer, offer_id)
    if offer is None or offer.user_id != user_id:
        raise RegistrationError("Exam not found.")
    if offer.key != expected_key:
        raise RegistrationError("This exam date changed in KUSSS; check it again.")
    account = _account(db, user_id)
    reg = registration_for(db, offer)

    def attempt(s: JkuSession) -> tuple[bool, str, str]:
        regs = kusss.parse_exam_registrations(s.kusss("szexaminationlist.action"))
        if is_registered(offer, regs):
            return True, "Already registered in KUSSS.", ""
        page, params = kusss.EXAM_SEARCH
        token, offers = kusss.parse_exam_offers(s.kusss(page, params))
        match = next((o for o in offers if o.key == offer.key), None)
        if match is None:
            raise RegistrationError("KUSSS no longer lists this exam date.")
        if not match.exam_id or not match.skz:
            raise NotOpen("Registration for this exam is not open.")
        if offer.exam_id and offer.exam_id != match.exam_id:
            raise RegistrationError("KUSSS shows a different exam under this date; check KUSSS.")
        offer.exam_id, offer.skz, offer.skz_label = match.exam_id, match.skz, match.skz_label[:64]
        if dry_run:
            return (
                False,
                f"Test run: the form for exam {match.exam_id} (SKZ {match.skz_label}) is ready. "
                "Nothing was sent.",
                "",
            )
        answer = kusss.page_message(s.register_exam(token or "", match.exam_id, match.skz))
        regs = kusss.parse_exam_registrations(s.kusss("szexaminationlist.action"))
        if is_registered(offer, regs):
            return True, "Registered.", answer
        raise RegistrationError(
            "KUSSS did not confirm the registration" + (f": {answer}" if answer else ".")
        )

    try:
        ok, message, answer = _with_session(db, account, attempt, opener)
    except NotOpen as e:
        if trigger != "auto":
            _log(reg, trigger, dry_run, False, str(e))
            db.commit()
        raise
    except (RegistrationError, JkuError, kusss.ParseError) as e:
        if not dry_run:
            reg.attempts += 1
            reg.last_attempt_at = utcnow()
        _log(reg, trigger, dry_run, False, str(e))
        db.commit()
        raise RegistrationError(str(e)) from e
    if not dry_run:
        reg.attempts += 1
        reg.last_attempt_at = utcnow()
    if ok:
        offer.registered = True
        reg.status = "registered"
    _log(reg, trigger, dry_run, True, message, answer)
    db.commit()
    db.refresh(reg)
    return reg


def set_auto(
    db: Session, user_id: int, offer_id: int, *, on: bool, expected_key: str
) -> Registration:
    offer = db.get(ExamOffer, offer_id)
    if offer is None or offer.user_id != user_id:
        raise RegistrationError("Exam not found.")
    if offer.key != expected_key:
        raise RegistrationError("This exam date changed in KUSSS; check it again.")
    reg = registration_for(db, offer)
    if on:
        if offer.registered:
            raise RegistrationError("You are already registered for this exam.")
        if offer.window_end and offer.window_end <= utcnow():
            raise RegistrationError("Registration for this exam has closed.")
        _account(db, user_id)
        reg.mode, reg.status = "auto", "planned"
    elif reg.mode == "auto" and reg.status == "planned":
        reg.mode = "confirm"
    db.commit()
    db.refresh(reg)
    return reg


# --------------------------------------------------------------------------- auto mode


def _notify(db: Session, user_id: int, title: str, body: str) -> None:
    from app.services import push

    try:
        push.notify(db, user_id, title, body, "/study")
    except Exception:  # noqa: BLE001 - a push failure never fails the registration
        log.exception("Sending the registration result failed")


def auto_task(db: Session, *, opener: Callable | None = None) -> dict[str, Any]:
    """Scheduler task (every minute, quiet): register armed exams when their window opens."""
    from app.services.scheduler import SkipRun

    armed = list(
        db.scalars(
            select(Registration).where(
                Registration.kind == "exam",
                Registration.mode == "auto",
                Registration.status == "planned",
            )
        )
    )
    if not armed:
        raise SkipRun("Nothing armed.")
    counts: dict[str, Any] = {}
    now = utcnow()
    due: list[tuple[Registration, ExamOffer]] = []
    for reg in armed:
        offer = db.scalar(
            select(ExamOffer).where(
                ExamOffer.user_id == reg.user_id, ExamOffer.key == reg.target_external_id
            )
        )
        if offer is None or offer.starts_at <= now:
            reg.status = "failed"
            _log(reg, "auto", False, False, "KUSSS no longer lists this exam date.")
            _notify(db, reg.user_id, f"Not registered: {reg.title}", "KUSSS no longer lists it.")
        elif offer.registered:
            reg.status = "registered"
        elif offer.window_end and offer.window_end <= now:
            reg.status = "failed"
            _log(reg, "auto", False, False, "Registration closed before Drift could register.")
            _notify(db, reg.user_id, f"Not registered: {reg.title}", "Registration has closed.")
        elif offer.exam_id or (offer.window_start and offer.window_start - LEAD <= now):
            due.append((reg, offer))
    db.commit()
    if not due:
        raise SkipRun("Nothing due.")
    for reg, offer in due:
        status = _run_armed(db, reg, offer, opener)
        counts[status] = counts.get(status, 0) + 1
    return counts


def _run_armed(db: Session, reg: Registration, offer: ExamOffer, opener: Callable | None) -> str:
    start = max(utcnow(), offer.window_start or utcnow())
    give_up = start + POLL_FOR
    submits = 0
    while True:
        try:
            register_exam(
                db,
                reg.user_id,
                offer.id,
                expected_key=offer.key,
                dry_run=False,
                trigger="auto",
                opener=opener,
            )
            db.refresh(reg)
            if reg.status != "registered":  # pragma: no cover - register_exam raises otherwise
                reg.status = "failed"
            break
        except NotOpen:
            if utcnow() >= give_up:
                _log(reg, "auto", False, False, "Registration did not open in time.")
                reg.status = "failed"
                break
        except RegistrationError as e:
            submits += 1
            if submits >= MAX_SUBMITS or "no longer lists" in str(e) or "rejected" in str(e):
                reg.status = "failed"
                break
        _sleep(POLL_SECONDS)
    db.commit()
    if reg.status == "registered":
        _notify(db, reg.user_id, f"Registered: {reg.title}", "Drift registered you in KUSSS.")
    else:
        last = (reg.log or [{}])[-1].get("message", "")
        _notify(db, reg.user_id, f"Not registered: {reg.title}", last)
    return reg.status
