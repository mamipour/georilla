import asyncio
import logging
import re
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
    bridge,
    capabilities,
    conversations,
    discover,
    experiments,
    health,
    observe,
    projects,
    validate,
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


# Set up when the server imports this module, before it writes its first line, so that with
# LOG_FORMAT=json every line of the process is JSON, the server's own start-up lines included.
logs.configure("api")

app = FastAPI(title="Georilla", version="0.1.0", lifespan=lifespan)


@app.exception_handler(IntegrityError)
def integrity_error_handler(_: Request, exc: IntegrityError) -> JSONResponse:
    """Unique-constraint violations (duplicate live rule, duplicate cache query, …) → 409."""
    constraint = getattr(exc.orig, "diag", None)
    name = getattr(constraint, "constraint_name", None) or "unique_violation"
    return JSONResponse(status_code=409, content={"detail": "conflict", "constraint": name})



@app.exception_handler(Exception)
def unhandled_error_handler(request: Request, _: Exception) -> JSONResponse:
    """Anything unexpected → 500 that still carries the request id, so a report can be matched to its log line."""
    request_id = getattr(request.state, "request_id", "")
    headers = {"x-request-id": request_id} if request_id else {}
    return JSONResponse(status_code=500, content={"detail": "server_error", "request_id": request_id}, headers=headers)


access_log = logging.getLogger("georilla.request")
_REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")


class RequestLog:
    """One log line per request, with an id that is also returned to the client.

    A plain ASGI wrapper, so a streamed response passes through untouched. The
    line is written when the response starts, so a long event stream is logged
    as it opens and `duration_ms` is the time to its first byte.
    """

    def __init__(self, inner) -> None:
        self.inner = inner

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.inner(scope, receive, send)
            return
        given = dict(scope.get("headers") or []).get(b"x-request-id", b"").decode("latin-1")
        request_id = given if _REQUEST_ID.fullmatch(given) else uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id     # request.state.request_id
        method, path = scope.get("method", ""), scope.get("path", "")
        started = time.perf_counter()

        def fields(**extra) -> dict:
            return {
                "request_id": request_id, "method": method, "path": path,
                "duration_ms": round((time.perf_counter() - started) * 1000), **extra,
            }

        async def tagged(message) -> None:
            if message["type"] == "http.response.start":
                message = {**message, "headers": [*message.get("headers", []), (b"x-request-id", request_id.encode())]}
                status = message["status"]
                if not path.startswith("/api/v1/health"):
                    access_log.log(
                        logging.WARNING if status >= 500 else logging.INFO,
                        "%s %s %s", method, path, status, extra=fields(status=status),
                    )
            await send(message)

        try:
            await self.inner(scope, receive, tagged)
        except Exception:
            access_log.exception("%s %s failed", method, path, extra=fields())
            raise


app.add_middleware(RequestLog)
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
app.include_router(discover.router, prefix=PREFIX)
app.include_router(bridge.router, prefix=PREFIX)
app.include_router(validate.router, prefix=PREFIX)
app.include_router(capabilities.router, prefix=PREFIX)
app.include_router(health.router, prefix=PREFIX)
