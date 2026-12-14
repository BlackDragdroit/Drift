"""The JKU session: SSO login in a real headless browser, then plain HTTP with its cookies.

JKU's login runs a device check in JavaScript (risk-based login). Drift does not fake it: the
login page runs in Chromium exactly as in any browser. Afterwards the cookies work for plain
HTTP requests, so every page read is a cheap GET with a pause in between (low request rate).

Read only. KUSSS pages go through an allowlist; anything that registers, de-registers or changes
data (above all `disenroll-study.action`, which leaves the degree programme) is refused here.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import unquote, urlparse

import httpx

log = logging.getLogger("app.jku")

MOODLE = "https://moodle.jku.at"
KUSSS = "https://www.kusss.jku.at/kusss/"
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0 Safari/537.36"
)
KUSSS_READ_PAGES = frozenset(
    {
        "listmystudentlvas.action",
        "gradeinfo.action",
        "szexaminationlist.action",
        "ical-multi-form-sz.action",
        "assignment-results.action",
        "timetable-start.action",
        "szsearchexam.action",
    }
)
# The one page Drift ever sends a form to. Signing off (`examinationregunreg.action`), course
# registration and above all `disenroll-study.action` are not reachable from this module.
KUSSS_EXAM_REGISTER = "examinationreg.action"
PAUSE_SECONDS = 1.0


class JkuError(RuntimeError):
    """Something went wrong talking to JKU; the message is safe to show."""


class LoginRejected(JkuError):
    """JKU refused the username or password."""


class SessionExpired(JkuError):
    pass


# --------------------------------------------------------------------------- login


def browser_login(username: str, password: str) -> list[dict[str, Any]]:
    """Log in via Moodle's SSO entry in headless Chromium; returns the cookies (incl. KUSSS)."""
    try:
        from playwright.sync_api import Error as PwError
        from playwright.sync_api import TimeoutError as PwTimeout
        from playwright.sync_api import sync_playwright
    except ImportError as e:  # pragma: no cover - depends on the install
        raise JkuError("The JKU login needs Playwright, which is not installed.") from e

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                context = browser.new_context(
                    locale="de-AT", timezone_id="Europe/Vienna", user_agent=None
                )
                page = context.new_page()
                page.goto(f"{MOODLE}/auth/shibboleth/index.php", timeout=60_000)
                page.wait_for_selector("input[name=Ecom_User_ID]", timeout=45_000)
                page.fill("input[name=Ecom_User_ID]", username)
                page.fill("input[name=Ecom_Password]", password)
                page.press("input[name=Ecom_Password]", "Enter")
                try:
                    page.wait_for_url(re.compile(r"^https://moodle\.jku\.at/"), timeout=60_000)
                except PwTimeout as e:
                    if page.locator("input[name=Ecom_Password]").count():
                        raise LoginRejected("JKU rejected the username or password.") from e
                    raise JkuError("The JKU login did not finish (no answer from the SSO).") from e
                # Open KUSSS once so its own session cookie exists too (same SSO, no new login).
                page.goto(f"{KUSSS}login.action", timeout=60_000)
                page.wait_for_url(re.compile(r"^https://www\.kusss\.jku\.at/"), timeout=60_000)
                return context.cookies()
            finally:
                browser.close()
    except PwError as e:
        raise JkuError(f"The login browser failed: {str(e).splitlines()[0][:200]}") from e


# --------------------------------------------------------------------------- HTTP session


@dataclass
class JkuSession:
    cookies: list[dict[str, Any]]
    pause: float = PAUSE_SECONDS
    _client: httpx.Client | None = field(default=None, init=False, repr=False)
    _sesskey: str | None = field(default=None, init=False, repr=False)
    _last: float = field(default=0.0, init=False, repr=False)

    @property
    def client(self) -> httpx.Client:
        if self._client is None:
            jar = httpx.Cookies()
            for c in self.cookies:
                jar.set(c["name"], c["value"], domain=c["domain"], path=c.get("path") or "/")
            self._client = httpx.Client(
                cookies=jar,
                headers={"User-Agent": USER_AGENT, "Accept-Language": "de-AT,de;q=0.9"},
                follow_redirects=True,
                timeout=httpx.Timeout(60, connect=15),
            )
        return self._client

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    def _wait(self) -> None:
        delay = self._last + self.pause - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        self._last = time.monotonic()

    def _get(self, url: str, **kw: Any) -> httpx.Response:
        self._wait()
        try:
            r = self.client.get(url, **kw)
        except httpx.HTTPError as e:
            raise JkuError(f"JKU did not answer ({type(e).__name__}).") from e
        if r.status_code >= 500:
            raise JkuError(f"JKU answered {r.status_code}.")
        return r

    # ---- KUSSS

    def kusss(self, page: str, params: dict[str, str] | None = None) -> str:
        if page not in KUSSS_READ_PAGES:
            raise JkuError(f"Drift does not open the KUSSS page {page!r}.")
        r = self._get(KUSSS + page, params=params)
        host = urlparse(str(r.url)).hostname
        if host != "www.kusss.jku.at" or "logout-confirm.action" not in r.text:
            raise SessionExpired("The KUSSS session has ended.")
        return r.text

    def register_exam(self, token: str, exam_id: str, skz: str) -> str:
        """Submit KUSSS's exam registration form for exactly one exam. Returns the answer page.

        The caller must have read the form just before (fresh `token`) and checked the exam.
        """
        if not re.fullmatch(r"\d{1,12}", exam_id) or not re.fullmatch(r"\d{1,6}", skz):
            raise JkuError("Unexpected exam or study programme id.")
        if not re.fullmatch(r"[0-9a-fA-F]{8,64}", token or ""):
            raise JkuError("The registration form has no valid token.")
        self._wait()
        try:
            r = self.client.post(
                KUSSS + KUSSS_EXAM_REGISTER,
                data={"token": token, f"examreg_action.{exam_id}": "on", f"skz.{exam_id}": skz},
                headers={"Referer": KUSSS + "szsearchexam.action?search=true&searchType=mylvas"},
            )
        except httpx.HTTPError as e:
            raise JkuError(f"KUSSS did not answer ({type(e).__name__}).") from e
        host = urlparse(str(r.url)).hostname
        if host != "www.kusss.jku.at" or "logout-confirm.action" not in r.text:
            raise SessionExpired("The KUSSS session has ended.")
        if r.status_code >= 400:
            raise JkuError(f"KUSSS answered {r.status_code}.")
        return r.text

    def kusss_calendar(self, url: str) -> str:
        parsed = urlparse(url)
        if parsed.hostname != "www.kusss.jku.at" or not parsed.path.endswith(
            "/published-calendar.action"
        ):
            raise JkuError("Unexpected calendar address.")
        r = self._get(url)
        if r.status_code != 200:
            raise JkuError(f"The KUSSS calendar answered {r.status_code}.")
        return r.text

    # ---- Moodle

    def _moodle_sesskey(self) -> str:
        if self._sesskey is None:
            r = self._get(f"{MOODLE}/my/")
            m = re.search(r'"sesskey":"([^"]+)"', r.text)
            if urlparse(str(r.url)).hostname != "moodle.jku.at" or not m or "/login/" in str(r.url):
                raise SessionExpired("The Moodle session has ended.")
            self._sesskey = m.group(1)
        return self._sesskey

    def moodle_ajax(self, *calls: tuple[str, dict[str, Any]]) -> list[Any]:
        """Run Moodle web-service functions the way the Moodle UI does; one answer per call."""
        key = self._moodle_sesskey()
        body = [{"index": i, "methodname": m, "args": a} for i, (m, a) in enumerate(calls)]
        self._wait()
        try:
            r = self.client.post(
                f"{MOODLE}/lib/ajax/service.php",
                params={"sesskey": key, "info": calls[0][0]},
                content=json.dumps(body),
                headers={"Content-Type": "application/json"},
            )
        except httpx.HTTPError as e:
            raise JkuError(f"Moodle did not answer ({type(e).__name__}).") from e
        try:
            answers = r.json()
        except ValueError as e:
            raise JkuError(f"Moodle answered {r.status_code} without JSON.") from e
        if isinstance(answers, dict) and answers.get("error"):
            if answers.get("errorcode") in ("invalidsesskey", "servicerequireslogin"):
                raise SessionExpired("The Moodle session has ended.")
            raise JkuError(f"Moodle refused the request: {answers.get('errorcode')}")
        if not isinstance(answers, list) or len(answers) != len(calls):
            raise JkuError("Moodle answered in an unexpected format.")
        for a in answers:
            exc = (a or {}).get("exception") or {}
            if exc.get("errorcode") in ("invalidsesskey", "servicerequireslogin"):
                raise SessionExpired("The Moodle session has ended.")
        return answers

    def moodle_pdf(self, view_url: str, max_bytes: int) -> tuple[str, str, bytes]:
        """Fetch a `mod/resource` file if it is a PDF: (outcome, filename, bytes).

        outcome is "ok", "not_pdf", "too_large" or "unavailable"; only "ok" carries bytes. Other
        files are not downloaded (the decision is made on the response headers). When Moodle shows
        the file inside a page instead of redirecting, the file link is taken from that page.
        """
        parsed = urlparse(view_url)
        if parsed.hostname != "moodle.jku.at" or parsed.path != "/mod/resource/view.php":
            raise JkuError("Unexpected Moodle file address.")
        url = f"{view_url}&redirect=1" if "?" in view_url else f"{view_url}?redirect=1"
        for _ in range(2):
            self._wait()
            try:
                with self.client.stream("GET", url) as r:
                    final = urlparse(str(r.url))
                    ctype = r.headers.get("content-type", "").split(";")[0].strip().lower()
                    if r.status_code == 200 and ctype == "text/html":
                        page = r.read().decode("utf-8", "replace")
                        if "/pluginfile.php/" not in final.path:
                            m = re.search(
                                r'(?:href|src|data)="(https://moodle\.jku\.at/[^"]*/pluginfile\.php/[^"]+)"',
                                page,
                            )
                            if m:
                                url = m.group(1).replace("&amp;", "&")
                                continue
                    if r.status_code != 200 or "/pluginfile.php/" not in final.path:
                        log.warning(
                            "Moodle file %s: status %s, ended at %s (%s)",
                            view_url,
                            r.status_code,
                            final.path,
                            ctype,
                        )
                        return "unavailable", "", b""
                    name = unquote(final.path.rsplit("/", 1)[-1]) or "file.pdf"
                    if ctype not in ("application/pdf", "application/x-pdf") and not (
                        ctype in ("application/octet-stream", "application/force-download")
                        and name.lower().endswith(".pdf")
                    ):
                        return "not_pdf", name, b""
                    if int(r.headers.get("content-length") or 0) > max_bytes:
                        return "too_large", name, b""
                    chunks, size = [], 0
                    for chunk in r.iter_bytes():
                        size += len(chunk)
                        if size > max_bytes:
                            return "too_large", name, b""
                        chunks.append(chunk)
                    return "ok", name, b"".join(chunks)
            except httpx.HTTPError as e:
                raise JkuError(f"Moodle did not answer ({type(e).__name__}).") from e
        return "unavailable", "", b""


# --------------------------------------------------------------------------- cookie cache

_cache: dict[int, list[dict[str, Any]]] = {}
_lock = threading.Lock()


def open_session(
    account_id: int, username: str, password: str, *, fresh: bool = False
) -> JkuSession:
    """A session for the account: cached cookies if any (memory only), else a new login."""
    with _lock:
        cookies = None if fresh else _cache.get(account_id)
    if cookies is None:
        log.info("JKU login for account %s", account_id)
        cookies = browser_login(username, password)
        with _lock:
            _cache[account_id] = cookies
    return JkuSession(cookies)


def forget_session(account_id: int) -> None:
    with _lock:
        _cache.pop(account_id, None)
