"""A viewer is read-only across the whole app (security review 2026-12-16).

``get_current_user`` refuses every write (any method but GET/HEAD/OPTIONS) from a viewer, so the
rule covers every router that authenticates. A handful of POST/PUT endpoints change no shared data
and are tagged ``viewer_allowed``; ``test_only_reviewed_endpoints_let_a_viewer_write`` pins that
list so a new exception is a deliberate, reviewed change.
"""

import uuid

from fastapi.routing import APIRoute
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

from app.core import db as db_mod
from app.domains.auth.deps import _VIEWER_ALLOWED_ATTR
from app.domains.auth.models import User
from app.domains.auth.security import create_access_token, hash_password
from app.main import app

BASE = "/api/v1"


async def _user(email: str, role: str) -> dict[str, str]:
    async with db_mod.SessionLocal() as db:
        await db.execute(delete(User).where(User.email == email))
        user = User(
            email=email,
            password_hash=hash_password("readonlypass"),
            full_name=role.title(),
            role=role,
            is_active=True,
            is_admin=role == "admin",
            auth_source="local",
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)
    return {"Authorization": f"Bearer {create_access_token(user.id, user.email, role)}"}


def _routes(routes, prefix=""):
    """Every APIRoute, including those behind FastAPI's lazily included routers."""
    for route in routes:
        if type(route).__name__ == "_IncludedRouter":
            context = route.include_context
            yield from _routes(
                route.original_router.routes, prefix + getattr(context, "prefix", "")
            )
        elif isinstance(route, APIRoute):
            yield prefix, route


def test_only_reviewed_endpoints_let_a_viewer_write() -> None:
    allowed = sorted(
        f"{sorted(route.methods)[0]} {prefix}{route.path}"
        for prefix, route in _routes(app.routes)
        if getattr(route.endpoint, _VIEWER_ALLOWED_ATTR, False)
    )
    assert allowed == [
        "DELETE /api/v1/auth/sessions/{family_id}",  # own sign-ins only (auth/sessions.py)
        "DELETE /api/v1/jobs/{job_id}/share-links/{link_id}",  # own links only (share router)
        # hands on a session of the viewer's own account, which stays read-only (auth/devices.py)
        "POST /api/v1/auth/devices/{user_code}/allow",
        "POST /api/v1/auth/devices/{user_code}/refuse",
        "POST /api/v1/auth/sessions/sign-out-others",
        "POST /api/v1/jobs/{job_id}/graph/lists/{list_id}/wireless-workbench/parse",
        # live DMX monitor: Link only listens, nothing reaches the rig (Samuel, 2026-12-26)
        "POST /api/v1/jobs/{job_id}/lighting/monitor",
        "POST /api/v1/jobs/{job_id}/lighting/monitor/stop",
        "POST /api/v1/jobs/{job_id}/share",
        # the view-only link for the QR codes of labels
        "POST /api/v1/reports/jobs/{job_id}/labels/links",
        "POST /api/v1/sync/utilities/{utility_id}/drift",
        "POST /api/v1/venues/{venue_id}/graph/lists/{list_id}/wireless-workbench/parse",
        "PUT /api/v1/auth/me",
    ]


async def test_a_viewer_can_read_but_not_change_anything(auth_headers) -> None:
    """Covers: jobs, channel lists, venues, the plot graph, undo, uploads (refused); reading the
    job, sharing a view-only link and editing one's own profile (allowed); a manager still edits."""
    viewer = await _user("ro-viewer@test.local", "viewer")
    manager = await _user("ro-manager@test.local", "manager")
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test", headers=auth_headers) as a:
        job = (await a.post(f"{BASE}/jobs", json={"title": f"RO {uuid.uuid4().hex[:6]}"})).json()
        venue = (await a.post(f"{BASE}/venues", json={"name": f"RO {uuid.uuid4().hex[:6]}"})).json()
    j = f"{BASE}/jobs/{job['id']}"
    async with AsyncClient(transport=transport, base_url="http://test", headers=viewer) as v:
        refused = [
            ("POST", f"{BASE}/jobs", {"title": "nope"}),
            ("PATCH", j, {"title": "renamed"}),
            ("DELETE", j, None),
            ("POST", f"{j}/channel-lists", {"name": "Main"}),
            ("POST", f"{j}/graph/devices", {"kind": "mic", "name": "SM58"}),
            ("POST", f"{j}/history/undo", None),
            ("POST", f"{BASE}/venues", {"name": "nope"}),
            ("DELETE", f"{BASE}/venues/{venue['id']}", None),
        ]
        for method, url, body in refused:
            kwargs = {"json": body} if body is not None else {}
            response = await v.request(method, url, **kwargs)
            assert response.status_code == 403, (method, url, response.status_code)
            assert "view-only" in response.json()["detail"]
        upload = await v.post(f"{BASE}/uploads", files={"file": ("a.png", b"x", "image/png")})
        assert upload.status_code == 403

        assert (await v.get(j)).status_code == 200
        assert (await v.post(f"{j}/share")).status_code == 200
        # a link that binds assets would give anyone holding it a write the viewer lacks
        assert (await v.post(f"{j}/share", params={"allow_asset_binding": True})).status_code == 403
        me = await v.put(
            f"{BASE}/auth/me", json={"email": "ro-viewer@test.local", "full_name": "V"}
        )
        assert me.status_code == 200, me.text

    async with AsyncClient(transport=transport, base_url="http://test", headers=manager) as m:
        assert (await m.patch(j, json={"title": "Manager edit"})).status_code == 200
        assert (await m.post(f"{j}/share", params={"allow_asset_binding": True})).status_code == 200
