"""A cap on how much of a request body the API reads.

Starlette and FastAPI read a JSON body whole into memory before any field limit of ours runs, and
the reverse proxy lets up to ~600 MB through on /api (an MVR import with every GDTF in it). Without
this, anyone, signed in or not, could send a few huge bodies to /auth/login and push the API out of
memory (whole-app review 2026-12-30).

The limit is chosen when the body is first read, because only then is the route known
(``scope["endpoint"]`` is filled in by routing before the endpoint reads its body):

- an endpoint that takes files (a ``File()`` / ``Form()`` parameter) may receive
  ``MAX_FIXTURE_IMPORT_BYTES``. Starlette spools the parts of a form to disk, and each endpoint
  checks its own file's size as before;
- an endpoint marked ``@large_body`` reads its body itself, in parts, and has its own limit (a
  lighting recording) so it gets the same;
- every other request gets ``MAX_REQUEST_BYTES`` (8 MB), far above any JSON the app sends.

A request over its limit gets 413 before more of it is read. A declared ``Content-Length`` over it
is refused without reading anything.
"""

import inspect
import json
from collections.abc import Callable

from fastapi import HTTPException, params, status
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_LARGE_BODY_ATTR = "__stagewire_large_body__"


def large_body(endpoint: Callable) -> Callable:
    """Mark an endpoint that streams its body and checks its size itself. Put it under the
    ``@router.<method>`` decorator, like ``viewer_allowed``."""
    setattr(endpoint, _LARGE_BODY_ATTR, True)
    return endpoint


class BodyTooLarge(HTTPException):
    """An HTTPException, so FastAPI passes it on from body parsing (where it turns any other error
    into a 400) and its exception handler answers 413."""

    def __init__(self) -> None:
        super().__init__(status.HTTP_413_CONTENT_TOO_LARGE, "The request is too large")


_takes_files: dict[int, bool] = {}


def _is_upload(endpoint) -> bool:
    if endpoint is None:
        return False
    if getattr(endpoint, _LARGE_BODY_ATTR, False):
        return True
    key = id(endpoint)
    if key not in _takes_files:
        try:
            parameters = inspect.signature(endpoint).parameters.values()
        except (TypeError, ValueError):
            parameters = []
        # File is a kind of Form, so this finds both
        _takes_files[key] = any(isinstance(p.default, params.Form) for p in parameters)
    return _takes_files[key]


class BodyLimitMiddleware:
    def __init__(self, app: ASGIApp, default_bytes: int, upload_bytes: int) -> None:
        self.app = app
        self.default_bytes = default_bytes
        self.upload_bytes = upload_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        declared = None
        for name, value in scope.get("headers") or []:
            if name == b"content-length" and value.isdigit():
                declared = int(value)
        limit: int | None = None
        seen = 0
        started = False

        def limit_now() -> int:
            nonlocal limit
            if limit is None:
                upload = _is_upload(scope.get("endpoint"))
                limit = self.upload_bytes if upload else self.default_bytes
            return limit

        async def limited_receive() -> Message:
            nonlocal seen
            if declared is not None and declared > limit_now():
                raise BodyTooLarge
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > limit_now():
                    raise BodyTooLarge
            return message

        async def watched_send(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, watched_send)
        except BodyTooLarge:
            # Read outside an endpoint (no handler turned it into a response) or after the
            # answer began
            if started:  # the endpoint answered before it read everything: nothing to add
                return
            body = json.dumps({"detail": "The request is too large"}).encode()
            await send(
                {
                    "type": "http.response.start",
                    "status": 413,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode()),
                        (b"connection", b"close"),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
