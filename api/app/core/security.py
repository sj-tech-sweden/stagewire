from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.responses import Response
from starlette.types import Scope

from app.core.config import get_settings

settings = get_settings()


def add_cors(app: FastAPI) -> None:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Total-Count"],
    )


# Uploaded files are user content served from the API's own origin. An uploaded SVG (or any file a
# browser sniffs as HTML) opened directly would run its scripts there, and from the API origin a
# script can call /api/v1/auth/refresh with the httpOnly refresh cookie and take over the session.
# ``sandbox`` gives the document an opaque origin with scripts off, and ``default-src 'none'`` stops
# it loading anything; ``nosniff`` keeps a .png from being read as HTML. The app shows uploads
# through <img>/canvas, where none of this applies, so plot images keep working.
UPLOAD_SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; sandbox"
    ),
    "X-Content-Type-Options": "nosniff",
    "Cross-Origin-Resource-Policy": "cross-origin",
}


class UploadStaticFiles(StaticFiles):
    """``/static`` (uploaded images) with the headers above on every response."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers.update(UPLOAD_SECURITY_HEADERS)
        return response
