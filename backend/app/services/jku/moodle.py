"""Parsers for Moodle's web AJAX answers (the same calls the Moodle dashboard makes)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.services.jku.kusss import ParseError

COURSES_CALL = (
    "core_course_get_enrolled_courses_by_timeline_classification",
    {"classification": "inprogress", "limit": 0, "offset": 0, "sort": "fullname"},
)
# Moodle caps limitnum at 50.
ACTION_EVENTS_CALL = ("core_calendar_get_action_events_by_timesort", {"limitnum": 50})
UPCOMING_CALL = ("core_calendar_get_calendar_upcoming_view", {"courseid": 1, "categoryid": 0})

# Activities whose dates are deadlines. Zoom/BigBlueButton slots duplicate KUSSS's timetable.
DEADLINE_MODULES = {"assign", "quiz", "workshop", "lesson", "choice", "feedback", "h5pactivity"}
SKIP_MODULES = {"zoom", "bigbluebuttonbn", "attendance"}


def ajax_data(answer: Any, what: str) -> Any:
    """The `data` of one AJAX answer, or ParseError with Moodle's error code."""
    if not isinstance(answer, dict):
        raise ParseError(f"Moodle answered {what} with something unexpected.")
    if answer.get("error"):
        code = (answer.get("exception") or {}).get("errorcode") or "error"
        raise ParseError(f"Moodle refused {what}: {code}")
    return answer.get("data")


def lva_numbers(shortname: str) -> tuple[str, list[str]]:
    """'2026W335014/5/22/23/26/30' -> ('2026W', ['335.014', '335.015', '335.022', ...]).

    Also '2026W359002-4' (a range) and '2026W318008'. Other shortnames give ('', []).
    """
    m = re.fullmatch(r"(\d{4}[WS])(\d{3})([\dA-Z]{3})((?:[/-][\dA-Z]{1,3})*)", shortname.strip())
    if not m:
        return "", []
    term, prefix, first, rest = m.groups()
    numbers = [first]
    for sep, part in re.findall(r"([/-])([\dA-Z]{1,3})", rest):
        if sep == "/":
            numbers.append(first[: 3 - len(part)] + part)
        elif part.isdigit() and first.isdigit():  # range: 002-4 -> 002, 003, 004
            start, end = int(first), int(first[: 3 - len(part)] + part)
            numbers += [f"{n:03d}" for n in range(start + 1, end + 1)]
    seen: list[str] = []
    for n in numbers:
        if f"{prefix}.{n}" not in seen:
            seen.append(f"{prefix}.{n}")
    return term, seen


@dataclass
class MoodleCourse:
    id: int
    shortname: str
    title: str
    url: str
    semester: str
    lva_numbers: list[str]


def parse_courses(data: Any) -> list[MoodleCourse]:
    if not isinstance(data, dict) or not isinstance(data.get("courses"), list):
        raise ParseError("Moodle course list has an unexpected shape.")
    out = []
    for c in data["courses"]:
        term, numbers = lva_numbers(c.get("shortname") or "")
        title = re.sub(r"<[^>]+>", "", c.get("fullname") or "").strip()
        out.append(
            MoodleCourse(
                id=int(c["id"]),
                shortname=c.get("shortname") or "",
                title=title,
                url=c.get("viewurl") or "",
                semester=term,
                lva_numbers=numbers,
            )
        )
    return out


@dataclass
class MoodleEvent:
    id: int
    kind: str  # deadline | other
    title: str
    starts_at: datetime  # naive UTC
    ends_at: datetime | None
    url: str
    course_id: int | None
    module: str
    detail: str


def _utc(ts: int) -> datetime:
    return datetime.fromtimestamp(ts, UTC).replace(tzinfo=None)


def parse_events(*answers: Any) -> list[MoodleEvent]:
    """Events from the action-events and upcoming-view answers, de-duplicated by id."""
    out: dict[int, MoodleEvent] = {}
    for data in answers:
        if not isinstance(data, dict) or not isinstance(data.get("events"), list):
            raise ParseError("Moodle event list has an unexpected shape.")
        for e in data["events"]:
            module = e.get("modulename") or ""
            if module in SKIP_MODULES or e.get("eventtype") == "site":
                continue
            start = e.get("timesort") or e.get("timestart")
            if not start:
                continue
            duration = int(e.get("timeduration") or 0)
            kind = "deadline" if module in DEADLINE_MODULES or e.get("isactionevent") else "other"
            name = re.sub(r"<[^>]+>", "", e.get("name") or e.get("activityname") or "").strip()
            out[int(e["id"])] = MoodleEvent(
                id=int(e["id"]),
                kind=kind,
                title=name[:255],
                starts_at=_utc(int(start)),
                ends_at=_utc(int(start) + duration) if duration else None,
                url=e.get("url") or e.get("viewurl") or "",
                course_id=int((e.get("course") or {}).get("id") or 0) or None,
                module=module,
                detail=(e.get("activitystr") or "")[:500],
            )
    return list(out.values())


@dataclass
class MoodleFile:
    cm_id: int
    name: str
    url: str
    section: str


def parse_course_files(state_json: Any) -> list[MoodleFile]:
    """File resources (`mod/resource`) listed in a course's `core_courseformat_get_state`."""
    if not isinstance(state_json, dict) or not isinstance(state_json.get("cm"), list):
        raise ParseError("Moodle course state has an unexpected shape.")
    sections = {str(s.get("id")): s.get("title") or "" for s in state_json.get("section") or []}
    return [
        MoodleFile(
            cm_id=int(cm["id"]),
            name=(cm.get("name") or "").strip(),
            url=cm.get("url") or "",
            section=sections.get(str(cm.get("sectionid")), ""),
        )
        for cm in state_json["cm"]
        if cm.get("module") == "resource" and cm.get("uservisible", True) and cm.get("url")
    ]
