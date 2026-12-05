"""Logging and error tracking, set up the same way for the API and the worker.

LOG_FORMAT=json writes one JSON object per line, for a log collector; anything
else writes plain lines for a terminal. Fields passed as ``extra=`` to a log
call become keys of the JSON object. With SENTRY_DSN set, unhandled errors and
logged errors are also sent to Sentry.
"""
from __future__ import annotations

import json
import logging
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
    _error_tracking(service)


def _error_tracking(service: str) -> None:
    dsn = settings.sentry_dsn.strip()
    if not dsn:
        return
    try:
        import sentry_sdk
    except ImportError:
        logger.warning("SENTRY_DSN is set but sentry-sdk is not installed; errors are not being tracked")
        return
    sentry_sdk.init(
        dsn=dsn, environment=settings.environment, server_name=service,
        # Questions, answers and provider responses are the user's research data: keep them out.
        send_default_pii=False, max_request_body_size="never", include_local_variables=False,
        traces_sample_rate=0.0,
    )
    sentry_sdk.set_tag("service", service)
    logger.info("error tracking on")
