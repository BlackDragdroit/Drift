from fastapi import APIRouter

from app.api import (
    auth,
    connections,
    dashboard,
    documents,
    exercises,
    files,
    flashcards,
    formulas,
    jobs,
    nodes,
    plans,
    practice,
    push,
    search,
    sessions,
    subjects,
    system,
    tasks,
)

api_router = APIRouter(prefix="/api")
for module in (
    auth,
    dashboard,
    subjects,
    plans,
    nodes,
    exercises,
    documents,
    jobs,
    practice,
    sessions,
    search,
    flashcards,
    formulas,
    system,
    connections,
    tasks,
    push,
    files,
):
    api_router.include_router(module.router)
