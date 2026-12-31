from fastapi import FastAPI
from sqlalchemy import text

from app import errors
from app.api.deps import Db
from app.api.v1 import (
    academics,
    agents,
    assessments,
    assistant,
    auth,
    materials,
    me,
    plans,
    progress,
    topics,
)
from app.platform.rate_limit import get_redis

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
    progress,
    plans,
    agents,
):
    app.include_router(module.router, prefix=PREFIX)


@app.get(f"{PREFIX}/health", tags=["system"])
def health(db: Db) -> dict[str, str]:
    db.execute(text("SELECT 1"))
    get_redis().ping()
    return {"status": "ok"}
