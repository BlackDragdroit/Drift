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
    learnharness,
    nodes,
    plans,
    practice,
    push,
    search,
    sessions,
    study,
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
    learnharness,
    study,
    files,
):
    api_router.include_router(module.router)
