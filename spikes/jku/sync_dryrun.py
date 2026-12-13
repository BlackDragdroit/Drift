"""Run Drift's real JKU sync once against a throwaway database (not your Drift data).

Asks for the JKU username and password (password hidden), keeps them in memory and in the
temporary database only, and deletes that database at the end. Lists Moodle files, downloads none.

    cd backend
    uv run playwright install chromium
    uv run python ../spikes/jku/sync_dryrun.py
"""

from __future__ import annotations

import getpass
import os
import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path

tmp = Path(tempfile.mkdtemp(prefix="drift-jku-dryrun-"))
os.environ.update(
    DATA_DIR=str(tmp),
    APP_PASSWORD="dryrun-not-used",
    SECRET_KEY="dryrun-secret-key-0123456789abcdef",
    CREDENTIALS_KEY="dryrun-credentials-key-0123456789abcdef",
    SCHEDULER_ENABLED="false",
)
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))


def main() -> None:
    import logging

    logging.basicConfig(level=logging.WARNING, format='%(levelname)s %(name)s: %(message)s')
    from sqlalchemy import select

    from app.core.db import get_sessionmaker, run_migrations
    from app.models.plan import Plan
    from app.models.study import Course, Grade, StudyEvent, SyncedFile
    from app.models.subject import Subject
    from app.models.user import User
    from app.services import connections
        from app.services.scheduler import scheduler

    user_name = input("JKU username (k-number): ").strip()
    password = getpass.getpass("JKU password (hidden): ")
    run_migrations()
    with get_sessionmaker()() as db:
        user = User(username="dryrun")
        db.add(user)
        db.flush()
        for name in (
            "Medizinische Bildgebung",
            "Machine Learning",
            "Mathematische Methoden für Medical Engineering",
            "Technische Mechanik 1",
        ):
            subject = Subject(user_id=user.id, name=name, slug=name.lower().replace(" ", "-"))
            db.add(subject)
            db.flush()
            db.add(Plan(subject_id=subject.id, key="p", title=name))
        db.commit()
        connections.save_account(db, user, "jku", user_name, password)
    password = ""

    print("Syncing (login takes ~20 s) …")
    run = scheduler.run("jku_sync", "manual")
    print(f"\nRun: {run.status} {run.message}")
    for k, v in sorted((run.counts or {}).items()):
        print(f"  {k}: {v}")

    with get_sessionmaker()() as db:
        print("\nCourses → subject:")
        for c in db.scalars(select(Course).order_by(Course.title)):
            s = db.get(Subject, c.subject_id) if c.subject_id else None
            print(f"  {c.lva_number} {c.kind:3} {c.title[:45]:45} moodle={c.moodle_course_id or '-':>6} → {s.name if s else '-'}")
        ev = list(db.scalars(select(StudyEvent)))
        print(f"\nEvents: {Counter(e.kind for e in ev)}")
        for e in sorted((e for e in ev if e.kind in ('exam', 'deadline')), key=lambda e: e.starts_at)[:12]:
            print(f"  {e.starts_at:%Y-%m-%d %H:%M} UTC {e.kind:8} {e.status:10} {e.title[:50]}")
        grades = list(db.scalars(select(Grade)))
        print(f"\nGrades: {len(grades)} ({sum(g.preliminary for g in grades)} preliminary, {sum(g.value is None for g in grades)} without a number)")
        for p in db.scalars(select(Plan)):
            print(f"  plan {p.title[:40]:40} exam_date={p.exam_date}")
        print(f"\nFiles: {Counter(f.outcome for f in db.scalars(select(SyncedFile)))}")
        for f in list(db.scalars(select(SyncedFile)))[:8]:
            print(f"  {f.section[:25]:25} {f.name[:50]}")


if __name__ == "__main__":
    try:
        main()
    finally:
        from app.core.db import reset_engine_for_tests

        reset_engine_for_tests()
        shutil.rmtree(tmp, ignore_errors=True)
        print(f"\nThrowaway database removed ({tmp}).")
