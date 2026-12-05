import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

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
