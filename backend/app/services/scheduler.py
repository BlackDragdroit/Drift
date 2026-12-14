"""Periodic background tasks inside the app process (nightly sync, maintenance, later the
registration watcher).

A task is a plain sync function over a DB session that returns optional counts. Every run is
recorded in `sync_runs`, which is also how "when did it last run" survives restarts. One run per
task at a time; a slow task never blocks the event loop (it runs in a worker thread).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.db import get_sessionmaker
from app.models.base import utcnow
from app.models.connection import SyncRun

log = logging.getLogger("app.scheduler")

TaskFn = Callable[[Session], dict[str, Any] | None]


class SkipRun(Exception):
    """Raised by a task that has nothing to do (e.g. no account connected)."""


@dataclass(frozen=True)
class Task:
    name: str
    interval: timedelta
    func: TaskFn
    description: str = ""
    quiet: bool = False  # a skipped run leaves no row (for tasks that check every minute)


class Scheduler:
    def __init__(self, tick_seconds: float = 30) -> None:
        self.tick = tick_seconds
        self.tasks: dict[str, Task] = {}
        self._running: set[str] = set()
        self._loop_task: asyncio.Task[None] | None = None

    def register(self, task: Task) -> None:
        self.tasks[task.name] = task

    def start(self) -> None:
        self._loop_task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._loop_task:
            self._loop_task.cancel()
            await asyncio.gather(self._loop_task, return_exceptions=True)

    async def _loop(self) -> None:
        while True:
            try:
                for name in self.due():
                    asyncio.create_task(asyncio.to_thread(self.run, name, "schedule"))
            except Exception:  # never let one bad tick kill the loop
                log.exception("Scheduler tick failed")
            await asyncio.sleep(self.tick)

    def due(self) -> list[str]:
        now = utcnow()
        with get_sessionmaker()() as db:
            due = []
            for task in self.tasks.values():
                if task.name in self._running:
                    continue
                last = db.scalar(
                    select(SyncRun.started_at)
                    .where(SyncRun.task == task.name, SyncRun.trigger == "schedule")
                    .order_by(SyncRun.started_at.desc())
                    .limit(1)
                )
                if last is None or now - last >= task.interval:
                    due.append(task.name)
            return due

    def is_running(self, name: str) -> bool:
        return name in self._running

    def run(self, name: str, trigger: str = "manual") -> SyncRun | None:
        """Run a task now in the calling thread. None if it is already running."""
        task = self.tasks[name]
        if name in self._running:
            return None
        self._running.add(name)
        try:
            with get_sessionmaker()() as db:
                run = SyncRun(task=name, trigger=trigger, status="running")
                db.add(run)
                db.commit()
                try:
                    counts = task.func(db) or {}
                    run.status, run.counts = "ok", counts
                except SkipRun as e:
                    db.rollback()
                    if task.quiet and trigger == "schedule":
                        db.delete(run)
                        db.commit()
                        return None
                    run.status, run.message = "skipped", str(e)
                except Exception as e:
                    db.rollback()
                    log.exception("Task %s failed", name)
                    run.status, run.message = "error", f"{type(e).__name__}: {e}"[:2000]
                run.finished_at = utcnow()
                db.add(run)
                db.commit()
                db.refresh(run)
                db.expunge(run)
                return run
        finally:
            self._running.discard(name)


def maintenance(db: Session) -> dict[str, Any]:
    from app.core.security import purge_expired_sessions

    purge_expired_sessions(db)
    res = db.execute(delete(SyncRun).where(SyncRun.started_at < utcnow() - timedelta(days=30)))
    db.commit()
    return {"old_runs_removed": res.rowcount or 0}


scheduler = Scheduler()
scheduler.register(
    Task(
        "maintenance",
        timedelta(days=1),
        maintenance,
        "Removes expired logins and sync-log entries older than 30 days.",
    )
)


def jku_sync(db: Session) -> dict[str, Any]:
    from app.services.jku.sync import task

    return task(db)


scheduler.register(
    Task(
        "jku_sync",
        timedelta(hours=6),
        jku_sync,
        "Reads courses, dates, exams and grades from KUSSS, and deadlines and new PDFs from "
        "Moodle.",
    )
)


def jku_autoreg(db: Session) -> dict[str, Any]:
    from app.services.jku.registration import auto_task

    return auto_task(db)


scheduler.register(
    Task(
        "jku_autoreg",
        timedelta(minutes=1),
        jku_autoreg,
        "Registers for exams marked for auto-registration as soon as KUSSS opens them.",
        quiet=True,
    )
)
