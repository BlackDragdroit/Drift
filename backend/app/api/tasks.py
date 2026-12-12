from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, status
from sqlalchemy import select

from app.core.deps import DB, CurrentUser
from app.models.connection import SyncRun
from app.schemas.api import SyncRunOut, TaskOut
from app.services.scheduler import scheduler

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.get("", response_model=list[TaskOut])
def list_tasks(db: DB, user: CurrentUser) -> list[TaskOut]:
    out = []
    for task in scheduler.tasks.values():
        last = db.scalar(
            select(SyncRun)
            .where(SyncRun.task == task.name)
            .order_by(SyncRun.started_at.desc())
            .limit(1)
        )
        out.append(
            TaskOut(
                name=task.name,
                description=task.description,
                interval_hours=task.interval.total_seconds() / 3600,
                running=scheduler.is_running(task.name),
                last_run=SyncRunOut.model_validate(last) if last else None,
            )
        )
    return out


@router.get("/runs", response_model=list[SyncRunOut])
def list_runs(db: DB, user: CurrentUser, limit: int = Query(20, ge=1, le=200)) -> list[SyncRunOut]:
    runs = db.scalars(select(SyncRun).order_by(SyncRun.started_at.desc()).limit(limit))
    return [SyncRunOut.model_validate(r) for r in runs]


@router.post("/{name}/run", status_code=202)
def run_task(name: str, background: BackgroundTasks, user: CurrentUser) -> dict[str, str]:
    if name not in scheduler.tasks:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such task.")
    if scheduler.is_running(name):
        raise HTTPException(status.HTTP_409_CONFLICT, "This task is already running.")
    background.add_task(scheduler.run, name, "manual")
    return {"status": "started"}
