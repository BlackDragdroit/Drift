# /// script
# requires-python = ">=3.12"
# dependencies = ["httpx>=0.27", "beautifulsoup4>=4.12"]
# ///
"""Spike: can Drift sign in through JKU SSO and read Moodle and KUSSS?

Asks for the JKU username and password at the prompt (the password is not echoed), keeps them in
memory only and stores nothing: no cookies, no credentials. Writes a structural report (page
titles, form field *names*, menu links, counts) to spikes/jku/out/report.json for the
investigation. Run:  uv run spikes/jku/sso_probe.py
"""

from __future__ import annotations

import getpass
import json
import re
import sys
from pathlib import Path
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

MOODLE = "https://moodle.jku.at"
KUSSS = "https://www.kusss.jku.at/kusss/"
IDP_HOST = "shibboleth.im.jku.at"
MFA_HINTS = re.compile(r"otp|totp|token|mfa|two.?factor|2fa|authenticator|verification code|einmal", re.I)

report: dict = {"steps": [], "moodle": {}, "kusss": {}, "verdict": {}}


def title(soup: BeautifulSoup) -> str:
    return soup.title.get_text(strip=True) if soup.title else ""


def log_step(label: str, resp: httpx.Response, soup: BeautifulSoup) -> None:
    forms = [
        {
            "action": f.get("action"),
            "fields": [i.get("name") for i in f.find_all(["input", "button", "select"]) if i.get("name")],
            "has_password": bool(f.find("input", {"type": "password"})),
        }
        for f in soup.find_all("form")
    ]
    errors = [e.get_text(" ", strip=True)[:200] for e in soup.select(".form-error, .alert, .error, .output--error")]
    report["steps"].append(
        {"step": label, "url": str(resp.url).split("?")[0], "status": resp.status_code, "title": title(soup),
         "forms": forms, "messages": errors}
    )
    print(f"  [{resp.status_code}] {label}: {title(soup) or str(resp.url).split('?')[0]}")


def form_data(form) -> dict[str, str]:
    data: dict[str, str] = {}
    for i in form.find_all("input"):
        name = i.get("name")
        if not name or i.get("type") in ("submit", "button", "image"):
            continue
        if i.get("type") in ("checkbox", "radio") and not i.has_attr("checked"):
            continue
        data[name] = i.get("value", "")
    return data


def follow_sso(client: httpx.Client, resp: httpx.Response, user: str, password: str, label: str) -> httpx.Response:
    """Walk the Shibboleth flow: local-storage step, login form, SAML POST back to the service."""
    for n in range(10):
        soup = BeautifulSoup(resp.text, "html.parser")
        log_step(f"{label} #{n}", resp, soup)
        form = soup.find("form")
        on_idp = IDP_HOST in str(resp.url)
        if form is None:
            return resp
        action = urljoin(str(resp.url), form.get("action") or str(resp.url))
        data = form_data(form)
        if form.find("input", {"type": "password"}):
            user_field = next((i.get("name") for i in form.find_all("input")
                               if i.get("type") in ("text", "email", None) and i.get("name")
                               and "user" in i.get("name", "").lower()), "j_username")
            pw_field = form.find("input", {"type": "password"}).get("name")
            data.update({user_field: user, pw_field: password, "_eventId_proceed": ""})
        elif "SAMLResponse" in data:
            pass  # auto-post back to the service provider
        elif on_idp and "shib_idp_ls_supported" in data:
            data.update({"shib_idp_ls_supported": "false", "_eventId_proceed": ""})
        elif on_idp and MFA_HINTS.search(" ".join(data) + " " + soup.get_text(" ")[:2000]):
            report["verdict"]["mfa"] = True
            print("  -> The JKU login asks for a second factor here. Stopping.")
            return resp
        elif on_idp:
            data.setdefault("_eventId_proceed", "")  # consent / attribute-release screen
        else:
            return resp
        resp = client.post(action, data=data)
    return resp


def probe_moodle(client: httpx.Client, user: str, password: str) -> None:
    print("Moodle:")
    resp = follow_sso(client, client.get(f"{MOODLE}/auth/shibboleth/index.php"), user, password, "moodle")
    page = client.get(f"{MOODLE}/my/")
    m = re.search(r'"sesskey":"([^"]+)"', page.text)
    report["moodle"]["logged_in"] = bool(m)
    if not m:
        print("  -> not logged in to Moodle")
        return
    sesskey = m.group(1)

    def ajax(method: str, args: dict):
        r = client.post(f"{MOODLE}/lib/ajax/service.php", params={"sesskey": sesskey, "info": method},
                        json=[{"index": 0, "methodname": method, "args": args}])
        out = r.json()[0]
        return out.get("data") if not out.get("error") else {"error": out.get("exception", {}).get("errorcode")}

    courses = ajax("core_course_get_enrolled_courses_by_timeline_classification",
                   {"classification": "inprogress", "limit": 0, "offset": 0, "sort": "fullname"})
    if isinstance(courses, dict) and "courses" in courses:
        report["moodle"]["courses_in_progress"] = len(courses["courses"])
        report["moodle"]["course_fields"] = sorted(courses["courses"][0]) if courses["courses"] else []
        first = courses["courses"][0]["id"] if courses["courses"] else None
    else:
        report["moodle"]["courses_error"] = courses
        first = None
    events = ajax("core_calendar_get_action_events_by_timesort", {"timesortfrom": 0, "limitnum": 20})
    report["moodle"]["action_events"] = (len(events.get("events", [])) if isinstance(events, dict) and "events" in events
                                         else events)
    if first:
        # Course contents (files) are not an AJAX-allowed function; check the course page instead.
        cp = BeautifulSoup(client.get(f"{MOODLE}/course/view.php", params={"id": first}).text, "html.parser")
        links = [a["href"] for a in cp.find_all("a", href=True) if "/mod/" in a["href"]]
        kinds = sorted({re.search(r"/mod/(\w+)/", h).group(1) for h in links if re.search(r"/mod/(\w+)/", h)})
        report["moodle"]["first_course_activity_types"] = kinds
        report["moodle"]["first_course_activity_links"] = len(links)
    print(f"  -> logged in, {report['moodle'].get('courses_in_progress', '?')} courses in progress")


def probe_kusss(client: httpx.Client, user: str, password: str) -> None:
    print("KUSSS:")
    resp = follow_sso(client, client.get(f"{KUSSS}login.action"), user, password, "kusss")
    home = client.get(f"{KUSSS}index.action")
    soup = BeautifulSoup(home.text, "html.parser")
    logged_in = bool(soup.find("a", href=re.compile(r"logout", re.I)))
    report["kusss"]["logged_in"] = logged_in
    report["kusss"]["menu"] = sorted(
        {(a.get_text(" ", strip=True)[:60], a["href"].split("?")[0]) for a in soup.find_all("a", href=True)
         if a["href"].endswith(".action") or ".action?" in a["href"]}
    )
    print(f"  -> {'logged in' if logged_in else 'not logged in'}, {len(report['kusss']['menu'])} menu links")


def main() -> None:
    user = input("JKU username (k-number): ").strip()
    password = getpass.getpass("JKU password (hidden): ")
    with httpx.Client(follow_redirects=True, timeout=30, headers={"User-Agent": "Drift-spike/0.1"}) as client:
        try:
            probe_moodle(client, user, password)
            if not report["verdict"].get("mfa"):
                probe_kusss(client, user, password)
        finally:
            password = ""
    report["verdict"].setdefault("mfa", False)
    report["verdict"]["moodle_ok"] = report["moodle"].get("logged_in", False)
    report["verdict"]["kusss_ok"] = report["kusss"].get("logged_in", False)
    out = Path(__file__).parent / "out" / "report.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nVerdict: {report['verdict']}\nReport: {out}")


if __name__ == "__main__":
    sys.exit(main())
