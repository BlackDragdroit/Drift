# /// script
# requires-python = ">=3.12"
# dependencies = ["playwright>=1.48"]
# ///
"""Spike: JKU SSO with a real headless browser (Playwright/Chromium), then read Moodle and KUSSS.

The login page runs as in any browser, including JKU's device check; nothing is faked. Asks for
the JKU username and password at the prompt (password hidden), keeps them in memory only and
stores nothing: the browser profile is temporary, no cookies are written to disk. Writes a
structural report to spikes/jku/out/browser_report.json.

    uv run --script spikes/jku/browser_probe.py            (headless)
    uv run --script spikes/jku/browser_probe.py --show     (visible window, to watch the flow)

First run once:  uv run --with playwright playwright install chromium
"""

from __future__ import annotations

import getpass
import json
import re
import sys
from pathlib import Path

from playwright.sync_api import TimeoutError as PwTimeout
from playwright.sync_api import sync_playwright

MOODLE = "https://moodle.jku.at"
KUSSS = "https://www.kusss.jku.at/kusss/"
MFA_HINTS = re.compile(r"otp|totp|token|mfa|two.?factor|2fa|authenticator|verification|bestätigungscode|einmal", re.I)

report: dict = {"steps": [], "moodle": {}, "kusss": {}, "verdict": {"mfa": False}}


def snapshot(page, label: str) -> None:
    forms = page.evaluate(
        """() => [...document.forms].map(f => ({action: (f.getAttribute('action')||'').split('?')[0],
             fields: [...f.elements].map(e => e.name).filter(Boolean)}))"""
    )
    report["steps"].append({"step": label, "url": page.url.split("?")[0], "title": page.title(), "forms": forms})
    print(f"  {label}: {page.title() or page.url.split('?')[0]}")


def login(page, user: str, password: str) -> bool:
    page.goto(f"{MOODLE}/auth/shibboleth/index.php")
    page.wait_for_selector("input[name=Ecom_User_ID]", timeout=30_000)
    snapshot(page, "login form")
    page.fill("input[name=Ecom_User_ID]", user)
    page.fill("input[name=Ecom_Password]", password)
    page.press("input[name=Ecom_Password]", "Enter")
    try:
        page.wait_for_url(re.compile(r"^https://moodle\.jku\.at/"), timeout=45_000)
        return True
    except PwTimeout:
        snapshot(page, "after password (not back at Moodle)")
        text = page.inner_text("body")[:3000]
        fields = " ".join(f for s in report["steps"][-1:] for form in s["forms"] for f in form["fields"])
        if MFA_HINTS.search(text + " " + fields):
            report["verdict"]["mfa"] = True
            print("  -> The JKU login asks for a second factor.")
        else:
            report["login_page_messages"] = [
                t.strip()[:200] for t in page.locator(".error, .alert, .msg, [role=alert]").all_inner_texts() if t.strip()
            ]
            print(f"  -> Login did not complete: {report.get('login_page_messages') or 'no message on page'}")
        return False


def probe_moodle(page) -> None:
    page.goto(f"{MOODLE}/my/")
    snapshot(page, "moodle dashboard")
    data = page.evaluate(
        """async () => {
          const key = window.M && M.cfg && M.cfg.sesskey;
          const call = async (methodname, args) => {
            const r = await fetch(`/lib/ajax/service.php?sesskey=${key}&info=${methodname}`,
              {method: 'POST', headers: {'Content-Type': 'application/json'},
               body: JSON.stringify([{index: 0, methodname, args}])});
            const [out] = await r.json();
            return out.error ? {error: (out.exception || {}).errorcode} : out.data;
          };
          const courses = await call('core_course_get_enrolled_courses_by_timeline_classification',
            {classification: 'inprogress', limit: 0, offset: 0, sort: 'fullname'});
          const events = await call('core_calendar_get_action_events_by_timesort', {timesortfrom: 0, limitnum: 50});
          return {courses, events};
        }"""
    )
    courses = data["courses"]
    if isinstance(courses, dict) and "courses" in courses:
        cs = courses["courses"]
        report["moodle"]["logged_in"] = True
        report["moodle"]["courses_in_progress"] = len(cs)
        report["moodle"]["course_fields"] = sorted(cs[0]) if cs else []
        report["moodle"]["course_shortnames"] = [c.get("shortname") for c in cs]
    else:
        report["moodle"]["logged_in"] = False
        report["moodle"]["courses_error"] = courses
        cs = []
    ev = data["events"]
    report["moodle"]["action_events"] = len(ev["events"]) if isinstance(ev, dict) and "events" in ev else ev
    if isinstance(ev, dict) and ev.get("events"):
        report["moodle"]["event_fields"] = sorted(ev["events"][0])
        report["moodle"]["event_kinds"] = sorted({e.get("modulename") or e.get("eventtype") for e in ev["events"]})
    if cs:
        page.goto(f"{MOODLE}/course/view.php?id={cs[0]['id']}")
        hrefs = page.eval_on_selector_all("a[href*='/mod/']", "els => els.map(e => e.href)")
        report["moodle"]["first_course_activity_types"] = sorted({m.group(1) for h in hrefs if (m := re.search(r"/mod/(\w+)/", h))})
        report["moodle"]["first_course_resource_links"] = sum("/mod/resource/" in h for h in hrefs)
    print(f"  -> Moodle: {report['moodle'].get('courses_in_progress', 'not logged in')} courses in progress, "
          f"{report['moodle'].get('action_events')} upcoming events")


def probe_kusss(page) -> None:
    page.goto(f"{KUSSS}login.action")
    try:
        page.wait_for_url(re.compile(r"^https://www\.kusss\.jku\.at/"), timeout=45_000)
    except PwTimeout:
        snapshot(page, "kusss (stuck in SSO)")
        report["kusss"]["logged_in"] = False
        return
    page.wait_for_load_state("networkidle")
    snapshot(page, "kusss home")
    links = page.eval_on_selector_all(
        "a[href*='.action']", "els => els.map(e => [e.innerText.trim().slice(0, 60), e.getAttribute('href').split('?')[0]])"
    )
    report["kusss"]["logged_in"] = any("logout" in h.lower() for _, h in links)
    report["kusss"]["menu"] = sorted({(t, h) for t, h in links if t})
    print(f"  -> KUSSS: {'logged in' if report['kusss']['logged_in'] else 'not logged in'}, "
          f"{len(report['kusss']['menu'])} menu links")


def main() -> None:
    show = "--show" in sys.argv
    user = input("JKU username (k-number): ").strip()
    password = getpass.getpass("JKU password (hidden): ")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not show)
        context = browser.new_context(locale="de-AT", timezone_id="Europe/Vienna")
        page = context.new_page()
        try:
            print("Login:")
            ok = login(page, user, password)
            password = ""
            if ok:
                print("Moodle:")
                probe_moodle(page)
                print("KUSSS:")
                probe_kusss(page)
        finally:
            password = ""
            context.close()
            browser.close()
    report["verdict"]["moodle_ok"] = report["moodle"].get("logged_in", False)
    report["verdict"]["kusss_ok"] = report["kusss"].get("logged_in", False)
    out = Path(__file__).parent / "out" / "browser_report.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nVerdict: {report['verdict']}\nReport: {out}")


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        import traceback

        err = Path(__file__).parent / "out" / "browser_error.txt"
        err.parent.mkdir(exist_ok=True)
        err.write_text(traceback.format_exc() + "\n" + json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\nFailed, details in {err}")
        input("Press Enter to close.")
        raise
