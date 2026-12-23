"""Logging for the API process.

Nothing configured Python logging before, so the root logger had no handler: Stagewire's own
``logger.info(...)`` lines (a Link connecting, a Stockwire push that failed and was skipped) were
dropped and only warnings reached the container log, through Python's last-resort handler.
Uvicorn configures only its own loggers. This gives the root logger one stream handler with a
timestamped format at ``LOG_LEVEL`` and leaves uvicorn's loggers as they are.
"""

import logging
import sys

FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def configure_logging(level: str) -> None:
    root = logging.getLogger()
    # idempotent: tests and reloads create the app more than once
    if not any(getattr(h, "_stagewire", False) for h in root.handlers):
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(logging.Formatter(FORMAT))
        handler._stagewire = True  # type: ignore[attr-defined]
        root.addHandler(handler)
    root.setLevel(getattr(logging, str(level).upper(), logging.INFO))
