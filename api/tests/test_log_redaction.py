"""Tokens in URLs never reach the log (review 2026-12-23, S3)."""

import logging

from uvicorn.logging import AccessFormatter, DefaultFormatter

from app.core.logging import RedactTokensFilter, configure_logging


def _format(formatter, msg, args, name="uvicorn.access"):
    record = logging.LogRecord(name, logging.INFO, __file__, 1, msg, args, None)
    RedactTokensFilter().filter(record)
    return formatter.format(record)


def test_access_lines_keep_the_path_but_not_the_token():
    line = _format(
        AccessFormatter('%(client_addr)s - "%(request_line)s" %(status_code)s', use_colors=False),
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:5000", "GET", "/api/v1/jobs/1/crew-sheets?token=eyJ.secret&x=1", "1.1", 200),
    )
    assert "eyJ.secret" not in line
    assert "/api/v1/jobs/1/crew-sheets?token=[redacted]&x=1" in line


def test_websocket_lines_lose_the_token():
    line = _format(
        DefaultFormatter("%(message)s", use_colors=False),
        '%s - "WebSocket %s" [accepted]',
        ("127.0.0.1:5000", "/api/v1/ws/sync-utilities?token=utility-secret"),
        name="uvicorn.error",
    )
    assert "utility-secret" not in line and "token=[redacted]" in line


def test_the_filter_is_on_uvicorns_loggers():
    configure_logging("INFO")
    for name in ("uvicorn.access", "uvicorn.error"):
        filters = logging.getLogger(name).filters
        assert sum(isinstance(f, RedactTokensFilter) for f in filters) == 1
