# /// script
# requires-python = ">=3.12"
# dependencies = ["playwright>=1.48", "httpx>=0.27"]
# ///
"""Phase 4 groundwork: capture the KUSSS pages around course and exam registration, read-only.

Same login as capture.py. Then it only opens pages with GET: the exam search for your courses,
each course's exam list and detail page, and the course catalogue start page. Every form on
those pages is recorded (action, method, field names and types), but no form is submitted and
no button is clicked. URLs that look like they change something (register, sign off, delete,
disenroll, …) are refused before they are opened.

Output: spikes/jku/out/registrations/ (git-ignored, contains your personal data; delete it when
Phase 4 is done). The username and password are asked at the prompt and never written.

    uv run --script spikes/jku/capture_registrations.py
"""

from __future__ import annotations

import getpass
import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import unquote

from playwright.sync_api import TimeoutError as PwTimeout
from playwright.sync_api import sync_playwright

KUSSS = "https://www.kusss.jku.at/kusss/"
MOODLE = "https://moodle.jku.at"
OUT = Path(__file__).parent / "out" / "registrations"
# Never open a URL containing any of these (case-insensitive).
FORBIDDEN = ("disenroll", "register", "registration", "signoff", "sign-off", "abmeld", "anmeld",
             "delete", "remove", "cancel", "confirm", "submit", "save", "edit", "logout")
summary: dict = {"pages": {}, "forms": {}}


def save(name: str, content: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(content, encoding="utf-8")


def safe(url: str) -> str:
    low = unquote(url).lower()
    bad = [w for w in FORBIDDEN if w in low]
    if bad:
        raise RuntimeError(f"refusing {url!r} (contains {bad})")
    return url


FORMS_JS = """() => [...document.forms].map(f => ({
  action: f.getAttribute('action'), method: (f.getAttribute('method') || 'get').toLowerCase(),
  fields: [...f.elements].map(e => ({tag: e.tagName.toLowerCase(), type: e.type || null,
    name: e.name || null, value: e.type === 'hidden' || e.type === 'submit' ? (e.value || '').slice(0, 60) : null,
    label: (e.value || e.textContent || '').trim().slice(0, 60)}))
}))"""


def grab(page, path: str, name: str) -> str:
    page.goto(safe(KUSSS + path))
    page.wait_for_load_state("networkidle")
    html = page.content()
    if "logout-confirm.action" not in html:
        raise RuntimeError(f"not logged in on {path}")
    save(f"{name}.html", html)
    forms = [f for f in page.evaluate(FORMS_JS) if "set-locale" not in (f["action"] or "") and "select-term" not in (f["action"] or "")]
    summary["pages"][name] = {"url": path, "bytes": len(html), "tables": html.count("<table")}
    summary["forms"][name] = forms
    time.sleep(1.5)
    return html


def login(page, user: str, password: str) -> bool:
    page.goto(f"{MOODLE}/auth/shibboleth/index.php")
    page.wait_for_selector("input[name=Ecom_User_ID]", timeout=30_000)
    page.fill("input[name=Ecom_User_ID]", user)
    page.fill("input[name=Ecom_Password]", password)
    page.press("input[name=Ecom_Password]", "Enter")
    try:
        page.wait_for_url(re.compile(r"^https://moodle\.jku\.at/"), timeout=45_000)
    except PwTimeout:
        return False
    page.goto(f"{KUSSS}login.action")
    try:
        page.wait_for_url(re.compile(r"^https://www\.kusss\.jku\.at/"), timeout=45_000)
    except PwTimeout:
        return False
    page.wait_for_load_state("networkidle")
    return True


def main() -> None:
    user = input("JKU username (k-number): ").strip()
    password = getpass.getpass("JKU password (hidden): ")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless="--show" not in sys.argv)
        context = browser.new_context(locale="de-AT", timezone_id="Europe/Vienna")
        page = context.new_page()
        try:
            print("Login …")
            ok = login(page, user, password)
            password = ""
            if not ok:
                print("Login did not complete.")
                return
            print("Exam search for my courses …")
            grab(page, "szsearchexam.action?search=true&searchType=mylvas", "szsearchexam_mylvas")
            print("My courses …")
            lvas = grab(page, "listmystudentlvas.action", "listmystudentlvas")
            course_ids = sorted(set(re.findall(r"sz-lvadetail-exams\.action\?courseId=([0-9A-Za-z%]+)", lvas)))
            print(f"Per-course exams and details ({len(course_ids)} courses) …")
            for i, cid in enumerate(course_ids):
                grab(page, f"sz-lvadetail-exams.action?courseId={cid}", f"lvadetail_exams_{i:02d}")
                if i < 3:
                    grab(page, f"sz-lvadetail-overview.action?courseId={cid}", f"lvadetail_overview_{i:02d}")
            print("Course catalogue start …")
            grab(page, "coursecatalogue-start.action?showFilters=false", "coursecatalogue_start")
        finally:
            password = ""
            context.close()
            browser.close()
    save("summary.json", json.dumps(summary, indent=2, ensure_ascii=False))
    for name, forms in summary["forms"].items():
        print(f"{name}: {len(forms)} form(s) " + ", ".join(f"{f['method']} {f['action']}" for f in forms))
    print(f"\nDone. Files in {OUT}")


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        import traceback

        save("capture_error.txt", traceback.format_exc() + "\n" + json.dumps(summary, indent=2, ensure_ascii=False))
        print(f"\nFailed, details in {OUT / 'capture_error.txt'}")
        input("Press Enter to close.")
        raise
