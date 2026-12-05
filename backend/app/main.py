import asyncio
import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from backend.app import logs
from backend.app.api import (
    auth,
    capabilities,
    conversations,
    experiments,
    health,
    observe,
    projects,
    worlds,
)
from backend.app.config import settings
from backend.app.services import embeddings


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # Warm the embedding model off the event loop so startup isn't blocked and
    # the first POST /injections doesn't pay the multi-second load cost.
    settings.check()
    logs.configure("api")
    warm_task = None
    if settings.embedding_warm_on_startup:
        warm_task = asyncio.create_task(asyncio.to_thread(embeddings.warm))
    yield
    if warm_task is not None and not warm_task.done():
        warm_task.cancel()


app = FastAPI(title="Georilla", version="0.1.0", lifespan=lifespan)


@app.exception_handler(IntegrityError)
def integrity_error_handler(_: Request, exc: IntegrityError) -> JSONResponse:
    """Unique-constraint violations (duplicate live rule, duplicate cache query, …) → 409."""
    constraint = getattr(exc.orig, "diag", None)
    name = getattr(constraint, "constraint_name", None) or "unique_violation"
    return JSONResponse(status_code=409, content={"detail": "conflict", "constraint": name})

access_log = logging.getLogger("georilla.request")


@app.middleware("http")
async def request_log(request: Request, call_next):
    """One log line per request, with an id that is also returned to the client."""
    request_id = request.headers.get("x-request-id", "")[:64] or uuid.uuid4().hex
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        access_log.exception("request failed", extra={
            "request_id": request_id, "method": request.method, "path": request.url.path,
            "duration_ms": round((time.perf_counter() - started) * 1000),
        })
        raise
    response.headers["X-Request-ID"] = request_id
    if not request.url.path.startswith("/api/v1/health"):
        access_log.log(
            logging.WARNING if response.status_code >= 500 else logging.INFO,
            "%s %s %s", request.method, request.url.path, response.status_code,
            extra={
                "request_id": request_id, "method": request.method, "path": request.url.path,
                "status": response.status_code, "duration_ms": round((time.perf_counter() - started) * 1000),
            },
        )
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.allowed_origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

PREFIX = "/api/v1"
app.include_router(auth.router, prefix=PREFIX)
app.include_router(projects.router, prefix=PREFIX)
app.include_router(worlds.router, prefix=PREFIX)
app.include_router(conversations.router, prefix=PREFIX)
app.include_router(experiments.router, prefix=PREFIX)
app.include_router(observe.router, prefix=PREFIX)
app.include_router(capabilities.router, prefix=PREFIX)
app.include_router(health.router, prefix=PREFIX)
