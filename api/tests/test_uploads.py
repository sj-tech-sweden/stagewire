"""Uploaded files are served with headers that keep an uploaded SVG from running scripts on the
API's origin (security review 2026-12-16): from there a script could call /auth/refresh with the
httpOnly cookie and take over the session."""

from httpx import ASGITransport, AsyncClient
from starlette.applications import Starlette
from starlette.routing import Mount

from app.core.security import UploadStaticFiles

SVG = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'


async def test_uploaded_files_are_sandboxed(tmp_path) -> None:
    (tmp_path / "evil.svg").write_bytes(SVG)
    (tmp_path / "plot.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    site = Starlette(routes=[Mount("/static", UploadStaticFiles(directory=tmp_path))])
    async with AsyncClient(transport=ASGITransport(app=site), base_url="http://test") as client:
        for name in ("evil.svg", "plot.png"):
            response = await client.get(f"/static/{name}")
            assert response.status_code == 200
            csp = response.headers["content-security-policy"]
            assert "sandbox" in csp and "default-src 'none'" in csp
            assert response.headers["x-content-type-options"] == "nosniff"
