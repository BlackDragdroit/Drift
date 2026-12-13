# /// script
# requires-python = ">=3.12"
# dependencies = ["playwright>=1.48", "httpx>=0.27"]
# ///
"""Phase 3 groundwork: capture the raw pages Drift's JKU sync has to parse.

Logs in with a real headless browser (as browser_probe.py), then only *reads*: an allowlist of
KUSSS pages (GET), Moodle's AJAX read functions and one course page. Nothing is clicked, posted
or submitted on KUSSS. Saves everything under spikes/jku/out/capture/ (git-ignored, contains your
personal data; delete it when Phase 3 is done). Also checks whether the browser's cookies work
for plain HTTP requests afterwards.

The username and password are asked at the prompt, kept in memory only, never written.

    uv run --script spikes/jku/capture.py
"""

from __future__ import annotations

import getpass
import json
import re
import sys
import time
from pathlib import Path

import httpx
from playwright.sync_api import TimeoutError as PwTimeout
from playwright.sync_api import sync_playwright

MOODLE = "https://moodle.jku.at"
KUSSS = "https://www.kusss.jku.at/kusss/"
# Read-only pages. Anything else (registration, and above all disenroll-study.action) is never opened.
KUSSS_PAGES = [
    "studentwelcome.action",
    "listmystudentlvas.action",
    "timetable-start.action",
    "ical-multi-form-sz.action",
    "szexaminationlist.action",
    "assignment-results.action",
    "gradeinfo.action",
    "steopinfo.action",
]
OUT = Path(__file__).parent / "out" / "capture"
summary: dict = {"kusss": {}, "moodle": {}, "cookies": [], "http_reuse": {}}


def save(name: str, content: str | bytes) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / name
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")


def login(page, user: str, password: str) -> bool:
    page.goto(f"{MOODLE}/auth/shibboleth/index.php")
    page.wait_for_selector("input[name=Ecom_User_ID]", timeout=30_000)
    page.fill("input[name=Ecom_User_ID]", user)
    page.fill("input[name=Ecom_Password]", password)
    page.press("input[name=Ecom_Password]", "Enter")
    try:
        page.wait_for_url(re.compile(r"^https://moodle\.jku\.at/"), timeout=45_000)
        return True
    except PwTimeout:
        save("login_failed.html", page.content())
        return False


MOODLE_JS = """async ([calls]) => {
  const key = M.cfg.sesskey;
  const out = {};
  for (const [name, methodname, args] of calls) {
    const r = await fetch(`/lib/ajax/service.php?sesskey=${key}&info=${methodname}`,
      {method: 'POST', headers: {'Content-Type': 'application/json'},
       body: JSON.stringify([{index: 0, methodname, args}])});
    out[name] = (await r.json())[0];
  }
  out._sesskey_len = key.length;
  out._version = (M.cfg.version || null);
  return out;
}"""


def capture_moodle(page) -> list[dict]:
    page.goto(f"{MOODLE}/my/")
    now = int(time.time())
    calls = [
        ["courses_inprogress", "core_course_get_enrolled_courses_by_timeline_classification",
         {"classification": "inprogress", "limit": 0, "offset": 0, "sort": "fullname"}],
        ["courses_all", "core_course_get_enrolled_courses_by_timeline_classification",
         {"classification": "all", "limit": 0, "offset": 0, "sort": "fullname"}],
        ["action_events", "core_calendar_get_action_events_by_timesort",
         {"timesortfrom": now - 14 * 86400, "limitnum": 100}],
        ["calendar_upcoming", "core_calendar_get_calendar_upcoming_view", {"courseid": 1, "categoryid": 0}],
    ]
    data = page.evaluate(MOODLE_JS, [calls])
    save("moodle_ajax.json", json.dumps(data, indent=2, ensure_ascii=False))
    courses = (data["courses_inprogress"].get("data") or {}).get("courses", [])
    summary["moodle"] = {
        "courses_inprogress": len(courses),
        "courses_all": len((data["courses_all"].get("data") or {}).get("courses", [])),
        "action_events": len((data["action_events"].get("data") or {}).get("events", [])),
        "errors": {k: v.get("exception", {}).get("errorcode") for k, v in data.items() if isinstance(v, dict) and v.get("error")},
    }
    # Course structure: the course page plus Moodle 4's course state (JSON) for the first course.
    for c in courses[:2]:
        page.goto(f"{MOODLE}/course/view.php?id={c['id']}")
        save(f"moodle_course_{c['id']}.html", page.content())
        state = page.evaluate(MOODLE_JS, [[["state", "core_courseformat_get_state", {"courseid": c["id"]}]]])
        save(f"moodle_course_{c['id']}_state.json", json.dumps(state, indent=2, ensure_ascii=False))
    return courses


def capture_kusss(page) -> None:
    page.goto(f"{KUSSS}login.action")
    try:
        page.wait_for_url(re.compile(r"^https://www\.kusss\.jku\.at/"), timeout=45_000)
    except PwTimeout:
        summary["kusss"]["error"] = "stuck in SSO"
        save("kusss_stuck.html", page.content())
        return
    page.wait_for_load_state("networkidle")
    for name in KUSSS_PAGES:
        assert "disenroll" not in name
        page.goto(KUSSS + name)
        page.wait_for_load_state("networkidle")
        html = page.content()
        save(f"kusss_{name.replace('.action', '')}.html", html)
        summary["kusss"][name] = {"final_url": page.url.split("?")[0], "bytes": len(html), "tables": html.count("<table")}
        time.sleep(1.5)  # low request rate


def check_http_reuse(context) -> None:
    """Can plain HTTP continue with the browser's cookies? (Decides the server design.)"""
    cookies = context.cookies()
    summary["cookies"] = sorted(
        {(c["domain"], c["name"], "session" if c.get("expires", -1) in (-1, 0) else time.strftime("%Y-%m-%d %H:%M", time.localtime(c["expires"]))) for c in cookies}
    )
    jar = httpx.Cookies()
    for c in cookies:
        jar.set(c["name"], c["value"], domain=c["domain"], path=c.get("path", "/"))
    headers = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"}
    with httpx.Client(cookies=jar, headers=headers, follow_redirects=True, timeout=30) as client:
        r = client.get(KUSSS + "listmystudentlvas.action")
        summary["http_reuse"]["kusss"] = {"status": r.status_code, "final": str(r.url).split("?")[0], "looks_logged_in": "logout" in r.text.lower()}
        r = client.get(f"{MOODLE}/my/")
        m = re.search(r'"sesskey":"([^"]+)"', r.text)
        summary["http_reuse"]["moodle_page"] = {"status": r.status_code, "final": str(r.url).split("?")[0], "sesskey": bool(m)}
        if m:
            r = client.post(
                f"{MOODLE}/lib/ajax/service.php",
                params={"sesskey": m.group(1), "info": "core_course_get_enrolled_courses_by_timeline_classification"},
                json=[{"index": 0, "methodname": "core_course_get_enrolled_courses_by_timeline_classification",
                       "args": {"classification": "inprogress", "limit": 0, "offset": 0, "sort": "fullname"}}],
            )
            body = r.json()[0] if r.headers.get("content-type", "").startswith("application/json") else {}
            summary["http_reuse"]["moodle_ajax"] = {"status": r.status_code, "courses": len((body.get("data") or {}).get("courses", [])), "error": body.get("error")}


def main() -> None:
    user = input("JKU username (k-number): ").strip()
    password = getpass.getpass("JKU password (hidden): ")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless="--show" not in sys.argv)
        context = browser.new_context(locale="de-AT", timezone_id="Europe/Vienna")
        page = context.new_page()
        try:
            print("Login …")
            if not login(page, user, password):
                print("Login did not complete; see out/capture/login_failed.html")
                return
            password = ""
            print("Moodle …")
            capture_moodle(page)
            print("KUSSS …")
            capture_kusss(page)
            print("Plain HTTP with the browser's cookies …")
            check_http_reuse(context)
        finally:
            password = ""
            context.close()
            browser.close()
    save("summary.json", json.dumps(summary, indent=2, ensure_ascii=False))
    print(json.dumps({k: v for k, v in summary.items() if k != "cookies"}, indent=2, ensure_ascii=False))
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
