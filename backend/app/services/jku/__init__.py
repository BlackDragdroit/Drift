"""JKU sync (read only): one SSO login, then KUSSS pages and Moodle's web AJAX over plain HTTP.

- `client`: the login (a real headless browser, JKU's device check runs as in any browser) and
  the HTTP session that reuses its cookies, with an allowlist of KUSSS pages.
- `kusss`, `moodle`: parsers, pure functions over HTML / JSON / iCal, tested against fixtures.
- `sync`: writes courses, events, grades and Moodle files into Drift.
"""
