"""RosterIQ API.   Run:  uvicorn backend.main:app --reload   ->  http://localhost:8000/docs"""
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import FastAPI, Request  # noqa: E402
from fastapi.exceptions import RequestValidationError  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402

from backend.routers import ALL_ROUTERS  # noqa: E402
from database.migrate import migrate  # noqa: E402
from services.common import ServiceError  # noqa: E402

log = logging.getLogger("rosteriq")

app = FastAPI(
    title="RosterIQ API",
    description="Smart Workforce & Roster Management System - Intelligent Workforce Planning. "
                "Conflict-Free Scheduling.\n\nAuthorize with a token from `POST /auth/login`.",
    version="1.0.0",
)
for r in ALL_ROUTERS:
    app.include_router(r)


@app.on_event("startup")
def _startup():
    info = migrate()  # additive + idempotent; backs up the DB before any schema change
    log.info("DB ready: %s", info)


@app.exception_handler(ServiceError)
async def service_error(_: Request, exc: ServiceError):
    return JSONResponse(status_code=exc.status, content={"detail": exc.message, "conflicts": exc.details})


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError):
    msgs = [f"{'.'.join(str(x) for x in e['loc'][1:])}: {e['msg']}" for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": "Invalid input.", "conflicts": msgs})


@app.exception_handler(Exception)
async def unhandled(_: Request, exc: Exception):
    log.exception("Unhandled error")
    return JSONResponse(status_code=500, content={"detail": "Internal server error.", "conflicts": []})
