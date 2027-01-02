from fastapi import FastAPI
from sqlalchemy import text

from app import errors
from app.api.deps import Db
from app.api.v1 import (
    academics,
    admin,
    agents,
    assessments,
    assignments,
    assistant,
    auth,
    cards,
    marks,
    materials,
    me,
    plans,
    progress,
    samples,
    site,
    topics,
    training,
)
from app.platform.store import get_redis
from app.services import operations

PREFIX = "/api/v1"

app = FastAPI(
    title="ExamReady AI",
    version="0.1.0",
    docs_url=f"{PREFIX}/docs",
    openapi_url=f"{PREFIX}/openapi.json",
    redoc_url=None,
)
errors.install(app)
for module in (
    auth,
    me,
    academics,
    materials,
    topics,
    assistant,
    assessments,
    assignments,
    progress,
    plans,
    cards,
    marks,
    training,
    agents,
    site,
    samples,
    admin,
):
    app.include_router(module.router, prefix=PREFIX)


@app.get(f"{PREFIX}/health", tags=["system"])
def health(db: Db) -> dict[str, str]:
    db.execute(text("SELECT 1"))
    get_redis().ping()
    return operations.health()
