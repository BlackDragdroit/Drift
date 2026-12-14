"""Parsers for the KUSSS pages Drift reads. Pure functions: HTML/iCal text in, plain data out.

Every parser raises `ParseError` when the page does not look as expected (layout change, an error
page, a logged-out page), so a sync step stops instead of writing half the data.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup, Tag

VIENNA = ZoneInfo("Europe/Vienna")
UTC = ZoneInfo("UTC")


class ParseError(ValueError):
    pass


# --------------------------------------------------------------------------- helpers


def _soup(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "html.parser")


def _text(node: Tag | None) -> str:
    return re.sub(r"\s+", " ", node.get_text(" ", strip=True)).strip() if node else ""


def _num(s: str) -> float | None:
    s = s.strip().replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def lva_number(raw: str) -> str:
    """'357180' / '357.180' / '534C01' -> '357.180' / '534.C01'."""
    raw = re.sub(r"[\s.]", "", raw).upper()
    return f"{raw[:3]}.{raw[3:]}" if len(raw) == 6 else raw


def _leaf_tables(soup: BeautifulSoup) -> list[Tag]:
    return [t for t in soup.find_all("table") if not t.find("table")]


def _table_rows(table: Tag) -> tuple[list[str], list[list[Tag]]]:
    """Header names (colspans expanded) and the data rows' cells, aligned to the header."""
    rows = table.find_all("tr")
    if not rows:
        return [], []
    header: list[str] = []
    for cell in rows[0].find_all(["th", "td"]):
        header += [_text(cell)] * int(cell.get("colspan", 1) or 1)
    body = []
    for row in rows[1:]:
        cells = row.find_all(["td", "th"], recursive=False)
        if len(cells) == len(header):
            body.append(cells)
    return header, body


def _find_table(soup: BeautifulSoup, *needles: str) -> Tag | None:
    for table in _leaf_tables(soup):
        if any(all(n in _text(row) for n in needles) for row in table.find_all("tr")[:3]):
            return table
    return None


def selected_term(html: str) -> str | None:
    sel = _soup(html).find("select", attrs={"name": "term"})
    if not sel:
        return None
    opt = sel.find("option", selected=True) or sel.find("option")
    return opt.get("value") if opt else None


def is_logged_in(html: str) -> bool:
    return "logout-confirm.action" in html or "logout.action" in html


# --------------------------------------------------------------------------- my courses


@dataclass
class KusssCourse:
    lva_number: str
    title: str
    kind: str
    ects: float | None
    semester: str
    url: str


def parse_my_courses(html: str, base: str) -> tuple[str, list[KusssCourse]]:
    """`listmystudentlvas.action` -> (semester code, courses)."""
    soup = _soup(html)
    term = selected_term(html)
    if not term:
        raise ParseError("No semester selector on the course list.")
    if "Keine LVAs" in html or "keine LVAs" in html:
        return term, []
    table = _find_table(soup, "LVA-Nr.", "Titel", "Typ")
    if table is None:
        raise ParseError("Course table not found.")
    header, rows = _table_rows(table)
    col = {name: i for i, name in reversed(list(enumerate(header)))}
    out = []
    for cells in rows:
        number = _text(cells[col["LVA-Nr."]])
        if not re.fullmatch(r"\d{3}\.[\dA-Z]{3}", number):
            continue
        title_cell = cells[col["Titel"]]
        link = title_cell.find("a")
        out.append(
            KusssCourse(
                lva_number=number,
                title=_text(title_cell),
                kind=_text(cells[col["Typ"]]),
                ects=_num(_text(cells[col["ECTS"]])) if "ECTS" in col else None,
                semester=term,
                url=base + link["href"] if link and link.get("href") else "",
            )
        )
    return term, out


# --------------------------------------------------------------------------- grades

GRADE_VALUES = {
    "sehr gut": 1.0,
    "gut": 2.0,
    "befriedigend": 3.0,
    "genügend": 4.0,
    "nicht genügend": 5.0,
}
PASSED_WITHOUT_GRADE = ("mit erfolg teilgenommen", "bestanden")


@dataclass
class KusssGrade:
    graded_on: date
    title: str
    lva_number: str
    semester: str
    grade: str
    value: float | None
    passed: bool
    code: str
    kind: str
    ects: float | None
    preliminary: bool

    @property
    def external_id(self) -> str:
        return f"{self.code or self.lva_number}:{self.semester}:{self.graded_on.isoformat()}"


def grade_value(grade: str) -> tuple[float | None, bool]:
    """(numeric value, passed) for a KUSSS grade text."""
    g = grade.strip().lower()
    if g in GRADE_VALUES:
        v = GRADE_VALUES[g]
        return v, v < 5
    m = re.fullmatch(r"([1-5])(?:\s*\(.*\))?", g)
    if m:
        v = float(m.group(1))
        return v, v < 5
    return None, any(p in g for p in PASSED_WITHOUT_GRADE)


def parse_grades(html: str) -> list[KusssGrade]:
    soup = _soup(html)
    tables = [
        t
        for t in _leaf_tables(soup)
        if (first := t.find("tr")) and all(n in _text(first) for n in ("Datum", "Titel", "Note"))
    ]
    if not tables:
        raise ParseError("No grade tables found.")
    out: dict[str, KusssGrade] = {}
    for table in tables:
        heading = table.find_previous(["h3", "h2", "h4"])
        preliminary = "vorläufig" in _text(heading).lower()
        header, rows = _table_rows(table)
        col = {name: i for i, name in enumerate(header)}
        for cells in rows:
            raw_date = _text(cells[col["Datum"]])
            try:
                graded_on = datetime.strptime(raw_date, "%d.%m.%Y").date()
            except ValueError:
                continue
            title_text = _text(cells[col["Titel"]])
            m = re.search(r"\((\w{6}),\s*(\d{4}[WS])\)", title_text)
            title = re.sub(r"\s*\(\w{6},\s*\d{4}[WS]\)", "", title_text).strip()
            grade_text = _text(cells[col["Note"]])
            value, passed = grade_value(grade_text)
            g = KusssGrade(
                graded_on=graded_on,
                title=title,
                lva_number=lva_number(m.group(1)) if m else "",
                semester=m.group(2) if m else "",
                grade=grade_text,
                value=value,
                passed=passed,
                code=_text(cells[col["Kurzbez."]]) if "Kurzbez." in col else "",
                kind=_text(cells[col["Typ"]]) if "Typ" in col else "",
                ects=_num(_text(cells[col["ECTS"]])) if "ECTS" in col else None,
                preliminary=preliminary,
            )
            # A final grade wins over the preliminary copy of the same exam.
            if g.external_id not in out or out[g.external_id].preliminary:
                out[g.external_id] = g
    return list(out.values())


# --------------------------------------------------------------------------- exam registrations


@dataclass
class ExamRegistration:
    """An exam the student is registered for (`szexaminationlist.action`)."""

    title: str
    lva_number: str
    semester: str
    on: date
    time: str
    location: str
    signoff_until: datetime | None = None
    window: str = ""


def _vienna(day: str, hm: str) -> datetime:
    return (
        datetime.strptime(f"{day} {hm}", "%d.%m.%Y %H:%M")
        .replace(tzinfo=VIENNA)
        .astimezone(UTC)
        .replace(tzinfo=None)
    )


def parse_exam_registrations(html: str) -> list[ExamRegistration]:
    soup = _soup(html)
    table = _find_table(soup, "Prüfung", "Prüfungsdatum")
    if table is None:
        if "Prüfungssuche" in html:
            return []  # no registrations: KUSSS shows only the search form
        raise ParseError("Exam list not found.")
    out: list[ExamRegistration] = []
    for row in table.find_all("tr")[1:]:
        cells = row.find_all("td", recursive=False)
        signoff = row.find("input", attrs={"name": re.compile(r"^signoff_registration_action\.")})
        if len(cells) >= 4 and signoff is not None:
            head = _text(cells[0])
            m = re.search(r"\((\w{6}),\s*(\d{4}[WS])\)", head)
            try:
                on = datetime.strptime(_text(cells[1]), "%d.%m.%Y").date()
            except ValueError:
                continue
            when = _text(cells[2])
            tm = re.match(r"(\d{1,2}:\d{2})\s*-\s*(\d{1,2}:\d{2})\s*Uhr\s*/\s*(.*)", when)
            out.append(
                ExamRegistration(
                    title=re.sub(r"\s*\(\w{6},\s*\d{4}[WS]\)", "", head).strip(),
                    lva_number=lva_number(m.group(1)) if m else "",
                    semester=m.group(2) if m else "",
                    on=on,
                    time=f"{tm.group(1)}–{tm.group(2)}" if tm else when,
                    location=tm.group(3).strip() if tm else "",
                )
            )
        elif out and len(cells) == 1:
            info = _text(cells[0])
            if mm := re.search(
                r"Abmeldeschluss:\s*\w+\.\s*(\d{2}\.\d{2}\.\d{4})\s+(\d{2}:\d{2})", info
            ):
                out[-1].signoff_until = _vienna(mm.group(1), mm.group(2))
            if mm := re.search(r"Anmeldezeitraum:\s*(.*)$", info):
                out[-1].window = mm.group(1).strip()
    return out


# --------------------------------------------------------------------------- exam offers

EXAM_SEARCH = ("szsearchexam.action", {"search": "true", "searchType": "mylvas"})
REGISTER_FORM = "examinationreg.action"


@dataclass
class ExamOffer:
    """An exam date of one of the student's courses (`szsearchexam.action`, "my courses").

    `exam_id` (and `skz`) exist only while registration is open: KUSSS then shows a checkbox
    `examreg_action.<id>` and a study-programme select `skz.<id>`. Before that, the row shows the
    registration window but no id, so the stable identity is `key` (course, term, date, time).
    """

    title: str
    lva_number: str
    semester: str
    on: date
    time_from: str  # "13:45", "" when KUSSS gives no time
    time_to: str
    location: str
    note: str = ""
    exam_id: str | None = None
    skz: str | None = None
    skz_label: str = ""
    capacity: int | None = None  # None: unlimited / unknown
    registered_count: int | None = None
    signoff_until: datetime | None = None
    window_start: datetime | None = None
    window_end: datetime | None = None

    @property
    def key(self) -> str:
        return f"{self.lva_number}:{self.semester}:{self.on.isoformat()}:{self.time_from}"

    @property
    def starts_at(self) -> datetime:
        return _vienna(self.on.strftime("%d.%m.%Y"), self.time_from or "00:00")

    @property
    def ends_at(self) -> datetime | None:
        if not self.time_to or self.time_to == self.time_from:
            return None
        return _vienna(self.on.strftime("%d.%m.%Y"), self.time_to)


_STAMP = r"(\d{2}\.\d{2}\.\d{4})\s+(\d{1,2}:\d{2})"


def _loose_lines(cell: Tag, *, skip: str) -> list[str]:
    """The cell's own text lines (split at <br>), without the `skip` element: KUSSS puts notes
    such as "Teilprüfung Schaltungstechnik" there, often twice (title and description)."""
    lines: list[str] = []
    buf: list[str] = []
    for node in cell.descendants:
        if isinstance(node, Tag):
            if node.name == "br" and buf:
                lines.append(" ".join(buf))
                buf = []
            continue
        if any(p.name == skip for p in node.parents if p is not cell and isinstance(p, Tag)):
            continue
        text = re.sub(r"\s+", " ", str(node)).strip()
        if text:
            buf.append(text)
    if buf:
        lines.append(" ".join(buf))
    return [line for line in lines if line]


def parse_exam_offers(html: str) -> tuple[str | None, list[ExamOffer]]:
    """The registration form's token and every exam date listed for the student's courses."""
    soup = _soup(html)
    form = soup.find("form", attrs={"action": re.compile(rf"(^|/){re.escape(REGISTER_FORM)}$")})
    if form is None:
        if "Keine Prüfungen" in html or "No exams" in html:
            return None, []
        raise ParseError("Exam registration list not found.")
    token_input = form.find("input", attrs={"name": "token"})
    token = token_input.get("value") if token_input else None
    out: list[ExamOffer] = []
    for row in form.find_all("tr"):
        cells = row.find_all("td", recursive=False)
        if len(cells) != 5 or cells[0].get("rowspan") != "2":
            continue
        head = _text(cells[1])
        m = re.search(r"\((\w{6}),\s*(\d{4}[WS])\)", head)
        try:
            on = datetime.strptime(_text(cells[2]), "%d.%m.%Y").date()
        except ValueError as e:
            raise ParseError(f"Unexpected exam date {_text(cells[2])!r}.") from e
        when = _text(cells[3])
        tm = re.match(r"(\d{1,2}:\d{2})\s*-\s*(\d{1,2}:\d{2})\s*Uhr\s*/\s*(.*)", when)
        t_from, t_to = (tm.group(1), tm.group(2)) if tm else ("", "")
        if t_from == "00:00" and t_to == "00:00":
            t_from = t_to = ""
        offer = ExamOffer(
            title=re.sub(r"\s*\(\w{6},\s*\d{4}[WS]\)", "", head).strip(),
            lva_number=lva_number(m.group(1)) if m else "",
            semester=m.group(2) if m else "",
            on=on,
            time_from=t_from,
            time_to=t_to,
            location=(tm.group(3).strip() if tm else when).strip(" /"),
        )
        box = cells[0].find("input", attrs={"type": "checkbox", "name": True})
        if box is not None and (mm := re.fullmatch(r"examreg_action\.(\d+)", box["name"])):
            offer.exam_id = mm.group(1)
            sel = cells[4].find("select", attrs={"name": f"skz.{offer.exam_id}"})
            opt = sel and (sel.find("option", selected=True) or sel.find("option"))
            if opt is not None:
                offer.skz, offer.skz_label = opt.get("value"), _text(opt)
        info_row = row.find_next_sibling("tr")
        info_cell = info_row.find("td") if info_row else None
        notes = _loose_lines(cells[1], skip="strong")
        info = ""
        if info_cell is not None:
            small = info_cell.find("small")
            info = _text(small) if small else ""
            notes += _loose_lines(info_cell, skip="small")
        offer.note = " · ".join(dict.fromkeys(notes))
        if info_cell is not None:
            if mm := re.search(r"TeilnehmerInnenzahl:\s*(\d+)", info):
                offer.capacity = int(mm.group(1))
            if mm := re.search(r"Anmeldungen:\s*(\d+)", info):
                offer.registered_count = int(mm.group(1))
            if mm := re.search(r"Abmeldeschluss:\s*\w*\.?\s*" + _STAMP, info):
                offer.signoff_until = _vienna(mm.group(1), mm.group(2))
            if mm := re.search(r"Anmeldezeitraum:\s*" + _STAMP + r"\s*-\s*" + _STAMP, info):
                offer.window_start = _vienna(mm.group(1), mm.group(2))
                offer.window_end = _vienna(mm.group(3), mm.group(4))
        out.append(offer)
    return token, out


def page_message(html: str) -> str:
    """KUSSS's feedback after a form was sent (error / info / success boxes), as plain text."""
    msgs: list[str] = []
    pattern = re.compile(r"(error|info|success|warning|message|hint)", re.I)
    for el in _soup(html).find_all(class_=pattern):
        if "error_icon" in (el.get("class") or []) or el.find(class_=pattern):
            continue
        t = _text(el)
        if 4 < len(t) < 400:
            msgs.append(t)
    return " · ".join(dict.fromkeys(msgs))[:500]


# --------------------------------------------------------------------------- iCal


def calendar_url(html: str) -> str | None:
    """The personal calendar subscription link on `ical-multi-form-sz.action`, if one exists."""
    for a in _soup(html).find_all("a", href=True):
        if "published-calendar.action" in a["href"] and "token=" in a["href"]:
            return a["href"]
    return None


@dataclass
class CalendarEvent:
    uid: str
    kind: str  # lecture | exam | other
    title: str
    starts_at: datetime  # naive UTC
    ends_at: datetime | None
    location: str
    detail: str
    lva_number: str = ""
    semester: str = ""
    extra: dict[str, str] = field(default_factory=dict)


def _unfold(text: str) -> list[str]:
    lines: list[str] = []
    for raw in text.replace("\r\n", "\n").split("\n"):
        if raw.startswith((" ", "\t")) and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    return lines


def _ical_unescape(v: str) -> str:
    return (
        v.replace("\\n", "\n").replace("\\N", "\n").replace("\\,", ",").replace("\\;", ";")
    ).replace("\\\\", "\\")


def _ical_time(params: str, value: str) -> datetime:
    value = value.strip()
    if value.endswith("Z"):
        return datetime.strptime(value, "%Y%m%dT%H%M%SZ")
    if "T" not in value:
        d = datetime.strptime(value, "%Y%m%d")
        return d
    tz = re.search(r"TZID=([^;:]+)", params)
    local = datetime.strptime(value, "%Y%m%dT%H%M%S").replace(
        tzinfo=ZoneInfo(tz.group(1)) if tz else VIENNA
    )
    return local.astimezone(UTC).replace(tzinfo=None)


def parse_calendar(text: str) -> list[CalendarEvent]:
    if "BEGIN:VCALENDAR" not in text:
        raise ParseError("Not an iCal calendar.")
    events: list[CalendarEvent] = []
    current: dict[str, tuple[str, str]] | None = None
    for line in _unfold(text):
        if line == "BEGIN:VEVENT":
            current = {}
        elif line == "END:VEVENT" and current is not None:
            if ev := _calendar_event(current):
                events.append(ev)
            current = None
        elif current is not None and ":" in line:
            name_params, value = line.split(":", 1)
            name, _, params = name_params.partition(";")
            current[name.upper()] = (params, value)
    return events


def _calendar_event(props: dict[str, tuple[str, str]]) -> CalendarEvent | None:
    if "UID" not in props or "DTSTART" not in props:
        return None
    uid = props["UID"][1].strip()
    summary = _ical_unescape(props.get("SUMMARY", ("", ""))[1]).strip()
    kind = "exam" if "-exam-" in uid else "lecture" if "-coursedate-" in uid else "other"
    m = re.search(r"\((\w{6})/(\d{4}[WS])\)\s*$", summary)
    title = re.sub(r"\s*\(\w{6}/\d{4}[WS]\)\s*$", "", summary)
    parts = [p.strip() for p in title.split(" / ") if p.strip()]
    if parts and parts[0] == "LVA-Prüfung":
        parts = parts[1:]
    title = parts[0] if parts else summary
    title = re.sub(r"^(VL|UE|KV|KS|VU|PR|SE|PS|AG|EX|PJ|RE|IK|VO|KO)\s+", "", title)
    end = props.get("DTEND")
    return CalendarEvent(
        uid=uid,
        kind=kind,
        title=title[:255],
        starts_at=_ical_time(*props["DTSTART"]),
        ends_at=_ical_time(*end) if end else None,
        location=_ical_unescape(props.get("LOCATION", ("", ""))[1]).strip()[:255],
        detail=re.sub(
            r"[ \t]+\n", "\n", _ical_unescape(props.get("DESCRIPTION", ("", ""))[1])
        ).strip()[:2000],
        lva_number=lva_number(m.group(1)) if m else "",
        semester=m.group(2) if m else "",
    )
