"""Logging and error tracking, set up the same way for the API and the worker.

LOG_FORMAT=json writes one JSON object per line, for a log collector; anything
else writes plain lines for a terminal. Fields passed as ``extra=`` to a log
call become keys of the JSON object. With SENTRY_DSN set, unhandled errors and
log lines at error level are also sent to Sentry.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import UTC, datetime

from backend.app.config import settings

logger = logging.getLogger(__name__)

# Attributes every LogRecord has; anything else on a record came from ``extra=``.
_STANDARD = set(logging.LogRecord("", 0, "", 0, "", (), None).__dict__) | {"message", "asctime", "taskName"}


class JsonFormatter(logging.Formatter):
    def __init__(self, service: str) -> None:
        super().__init__()
        self.service = service

    def format(self, record: logging.LogRecord) -> str:
        row = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname.lower(),
            "service": self.service,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key, value in record.__dict__.items():
            if key not in _STANDARD and not key.startswith("_"):
                row[key] = value
        if record.exc_info:
            row["exception"] = self.formatException(record.exc_info)
        return json.dumps(row, default=str)


def _not_a_crash_repeat(record: logging.LogRecord) -> bool:
    """Drop the server's own report of a crashed request: the request log already wrote it, with its id."""
    return not str(record.msg).startswith("Exception in ASGI application")


def configure(service: str) -> None:
    """Install the log format and, when a DSN is set, error tracking. Safe to call twice."""
    handler = logging.StreamHandler()
    if settings.log_format == "json":
        handler.setFormatter(JsonFormatter(service))
    else:
        handler.setFormatter(logging.Formatter(
            "%(asctime)s  %(levelname)-7s  %(name)s  %(message)s", datefmt="%H:%M:%S",
        ))
    handler.georilla = True
    root = logging.getLogger()
    # Replace only a handler this function installed earlier; leave anyone else's in place.
    root.handlers[:] = [h for h in root.handlers if not getattr(h, "georilla", False)] + [handler]
    root.setLevel(settings.log_level.upper())
    # uvicorn installs handlers of its own. Send its messages through this one instead, so the
    # output has one format, and drop its access lines: every request is already logged with an id.
    for name in ("uvicorn", "uvicorn.error"):
        server = logging.getLogger(name)
        server.handlers[:] = []
        server.propagate = True
    access = logging.getLogger("uvicorn.access")
    access.handlers[:] = []
    access.propagate = False
    crashes = logging.getLogger("uvicorn.error")
    crashes.filters[:] = [f for f in crashes.filters if f is not _not_a_crash_repeat] + [_not_a_crash_repeat]
    _error_tracking(service)


# Questions, answers and provider responses are the user's research data, so everything the SDK
# would gather by itself is switched off: who is signed in, cookies, headers, query strings,
# request and response bodies, model prompts and replies, SQL parameters and the local variables
# of each stack frame. What still leaves the server is the error itself: its type, its message,
# the stack trace with the surrounding source lines, and the text of any log line at error level.
_OFF = {"mode": "off"}
_COLLECT = {
    "user_info": False,
    "cookies": _OFF,
    "http_headers": {"request": _OFF},
    "http_bodies": [],
    "url_query_params": _OFF,
    "graphql": {"document": False, "variables": False},
    "gen_ai": {"inputs": False, "outputs": False},
    "mcp": {"inputs": False, "outputs": False},
    "database_query_data": False,
    "queues": False,
    "stack_frame_variables": False,
}


def _error_tracking(service: str) -> None:
    dsn = settings.sentry_dsn.strip()
    if not dsn:
        return
    try:
        import sentry_sdk
        from sentry_sdk.integrations.logging import LoggingIntegration
    except ImportError:
        logger.warning("SENTRY_DSN is set but sentry-sdk is not installed; errors are not being tracked")
        return
    if settings.log_format == "json":
        # The SDK writes a plain-text setup hint to stderr when it starts; keep the stream JSON only.
        os.environ.setdefault("SENTRY_AGENT_HINTS", "0")
    try:
        sentry_sdk.init(
            dsn=dsn, environment=settings.environment, server_name=service,
            max_request_body_size="never", data_collection=_COLLECT,
            traces_sample_rate=settings.sentry_traces_sample_rate,
            # The worker catches every failure and logs it, so a log line at error level has to
            # become an event or nothing from the worker would arrive. Lower levels stay here:
            # they are neither forwarded as logs nor attached to an event as its history.
            integrations=[LoggingIntegration(level=None, event_level=logging.ERROR, breadcrumb_level=None)],
        )
        sentry_sdk.set_tag("service", service)
    except Exception as exc:        # a bad DSN must not stop the API or the worker from starting
        logger.error("error tracking could not start: %s", exc)
        return
    logger.info("error tracking on")
