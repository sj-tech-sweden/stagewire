"""Logging for the API process.

Nothing configured Python logging before, so the root logger had no handler: Stagewire's own
``logger.info(...)`` lines (a Link connecting, a Stockwire push that failed and was skipped) were
dropped and only warnings reached the container log, through Python's last-resort handler.
Uvicorn configures only its own loggers. This gives the root logger one stream handler with a
timestamped format at ``LOG_LEVEL`` and leaves uvicorn's loggers as they are.
"""

import logging
import re
import sys

FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


# Crew share links, the job and Link sockets and the crew routes carry their credential in the URL
# (``?token=...``), and uvicorn logs every request's full URL. Whoever reads the container log
# could otherwise open crew links, or act as a user until their access token runs out.
_TOKEN_IN_URL = re.compile(r"((?:^|[?&])(?:token|access_token)=)[^&\s\"]+", re.IGNORECASE)


def redact_url_tokens(text: str) -> str:
    return _TOKEN_IN_URL.sub(r"\1[redacted]", text)


class RedactTokensFilter(logging.Filter):
    """Blank ``token=`` values in a log line (uvicorn's access and WebSocket lines)."""

    def filter(self, record: logging.LogRecord) -> bool:
        # The arguments are rewritten, not the formatted line: uvicorn's access formatter unpacks
        # ``record.args`` (client, method, path, version, status) itself.
        if isinstance(record.args, tuple):
            record.args = tuple(
                redact_url_tokens(arg) if isinstance(arg, str) else arg for arg in record.args
            )
        elif isinstance(record.args, dict):
            record.args = {
                key: redact_url_tokens(arg) if isinstance(arg, str) else arg
                for key, arg in record.args.items()
            }
        if isinstance(record.msg, str):
            record.msg = redact_url_tokens(record.msg)
        return True


_REDACTED_LOGGERS = ("uvicorn.access", "uvicorn.error", "uvicorn")


def configure_logging(level: str) -> None:
    root = logging.getLogger()
    # idempotent: tests and reloads create the app more than once
    if not any(getattr(h, "_stagewire", False) for h in root.handlers):
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(logging.Formatter(FORMAT))
        handler._stagewire = True  # type: ignore[attr-defined]
        root.addHandler(handler)
    root.setLevel(getattr(logging, str(level).upper(), logging.INFO))
    for name in _REDACTED_LOGGERS:
        logger = logging.getLogger(name)
        if not any(isinstance(f, RedactTokensFilter) for f in logger.filters):
            logger.addFilter(RedactTokensFilter())
