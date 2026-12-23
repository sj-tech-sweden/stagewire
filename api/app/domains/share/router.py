"""Job-scoped, login-free sharing for the day-of-show crew mobile view.

A logged-in user mints a share token (``POST /jobs/{job_id}/share``); the token is a
signed JWT carrying the job id and a ``view`` scope. Asset assignment is an optional,
explicit capability on the token; all other share-view behavior remains read-only.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.domains.audio.models import ProductionJob
from app.domains.audio.schemas import ProductionJobRead
from app.domains.auth.deps import can_edit, get_current_user, viewer_allowed
from app.domains.auth.models import User
from app.domains.auth.security import verify_share_token
from app.domains.graph import schemas as graph_schemas
from app.domains.graph.models import GraphDevice
from app.domains.graph.router import (
    bind_asset_for_job,
    read_job_graph,
    unbind_asset_for_job,
)
from app.domains.share import service as share_service
from app.domains.share.models import ShareLink
from app.domains.stockwire.router import _catalog_client

router = APIRouter(prefix="/jobs/{job_id}", tags=["share"])
SHARED_ASSET_FIELDS = (
    "id",
    "product_id",
    "asset_tag",
    "serial_number",
    "barcode",
    "qr_code",
    "rfid",
    "description",
    "name",
)


@router.post("/share", status_code=200)
@viewer_allowed
async def create_share_link(
    job_id: UUID,
    db: AsyncSession = Depends(get_db),
    _user=Depends(get_current_user),
    ttl_minutes: int | None = Query(
        None,
        ge=0,
        le=60 * 24 * 30,
        description="Token lifetime in minutes; 0 = never expires. Omit to use the server default.",
    ),
    locale: str | None = Query(
        None,
        description="Display locale the crew link should open in (e.g. 'en', 'sv'). "
        "Embeds in the token so the link carries its own language.",
    ),
    allow_asset_binding: bool = Query(
        False,
        description=(
            "Allow anyone with the share link to bind or unbind Stockwire assets for this job."
        ),
    ),
):
    """Mint a share token, optionally allowing job-scoped Stockwire asset assignment.

    Requires a normal user session. Links remain view-only unless asset binding is explicitly
    enabled; the creator's current UI locale is embedded so the link carries its own language.
    A viewer may share a view-only link (it shows nothing they cannot already see), but not one
    that binds assets: that would hand anyone with the link a write a viewer does not have.
    """
    if allow_asset_binding and not can_edit(_user):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Only editors can share a link that assigns assets"
        )
    if ttl_minutes == 0 and not can_edit(_user):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Only editors can share a link that never expires"
        )
    if await db.get(ProductionJob, job_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    link, token = await share_service.mint_share_link(
        db,
        job_id,
        created_by=_user.id,
        ttl_minutes=ttl_minutes,
        locale=locale,
        can_bind_assets=allow_asset_binding,
    )
    return {"token": token, "id": str(link.id)}


def _link_out(link: ShareLink, creators: dict[int, User], me: User) -> dict:
    creator = creators.get(link.created_by) if link.created_by is not None else None
    return {
        "id": str(link.id),
        "created_at": link.created_at.isoformat(),
        "expires_at": link.expires_at.isoformat() if link.expires_at else None,
        "can_bind_assets": link.can_bind_assets,
        "created_by": (creator.full_name or creator.email) if creator else None,
        "mine": link.created_by == me.id,
        "can_revoke": link.created_by == me.id or can_edit(me),
    }


@router.get("/share-links")
async def list_share_links(
    job_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """The job's share links that still work, newest first (old links made before this list
    existed are not shown; "revoke all" stops them too)."""
    if await db.get(ProductionJob, job_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    links = await share_service.list_live_links(db, job_id)
    creator_ids = {link.created_by for link in links if link.created_by is not None}
    creators = (
        {u.id: u for u in (await db.scalars(select(User).where(User.id.in_(creator_ids)))).all()}
        if creator_ids
        else {}
    )
    return {"items": [_link_out(link, creators, user) for link in links]}


@router.delete("/share-links/{link_id}", status_code=204)
@viewer_allowed
async def revoke_share_link(
    job_id: UUID,
    link_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> None:
    """Revoke one link. Editors may revoke any link; a viewer only the links they made."""
    link = await db.get(ShareLink, link_id)
    if link is None or link.job_id != job_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Share link not found")
    if link.created_by != user.id and not can_edit(user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only editors can revoke others' links")
    await share_service.revoke_link(db, link)


@router.post("/share-links/revoke-all")
async def revoke_all_share_links(
    job_id: UUID,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> dict:
    """Revoke every share link of the job, including old links made before links were listed.

    Editors only (a viewer is refused by ``get_current_user``, this is not ``viewer_allowed``).
    """
    if await db.get(ProductionJob, job_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    return {"revoked": await share_service.revoke_all_links(db, job_id)}


@router.get("/mobile-view")
async def mobile_view(
    job_id: UUID,
    token: str = Query(..., description="Share token from POST /jobs/{job_id}/share"),
    db: AsyncSession = Depends(get_db),
):
    """Crew projection, with asset writes enabled only by an explicitly scoped token.

    Authenticated solely by the share token; no user session is required.
    """
    claims = await _verify_view_token(db, token, job_id)

    job = await db.get(ProductionJob, job_id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")

    graph = await read_job_graph(db, job_id)
    # The full job carries the stage/venue geometry the crew view redraws as the same stage frame
    # the workspace canvas uses, so the read-only map looks and feels identical to the editor.
    # The token's locale is echoed so the read-only view can apply it before it renders (the link
    # itself carries the language; there is no user session to derive one from).
    return {
        "job": ProductionJobRead.model_validate(job).model_dump(mode="json"),
        "graph": graph.model_dump(mode="json"),
        "locale": claims.get("locale"),
        "can_bind_assets": claims.get("can_bind_assets") is True,
    }


async def _verify_view_token(db: AsyncSession, token: str, job_id: UUID) -> dict:
    """The claims of a share token that is valid, not revoked and scoped to this job (401
    otherwise)."""
    try:
        claims = verify_share_token(token)
        if str(claims.get("job_id")) != str(job_id):
            raise ValueError("Token is for a different job")
        await share_service.check_share_link(db, claims)
    except ValueError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc
    return claims


@router.get("/crew-sheets")
async def crew_sheets(
    job_id: UUID,
    token: str = Query(..., description="Share token from POST /jobs/{job_id}/share"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """The read-only lists the crew view shows next to the gear: sound, lights and video.

    Authenticated solely by the share token and strictly read-only. It reuses the same readers the
    editor's own endpoints use (so the crew sees exactly what the editor does), one entry per
    channel list with its console summary, fader map and soft-patch sockets, the lighting
    fixtures with their DMX flags, and the video lists with their patch sheets. Each section is
    empty when the job has no data for it; the page hides tabs for empty sections.
    """
    await _verify_view_token(db, token, job_id)
    # imported here: these routers import much of the app and the share router must stay light
    from app.domains.audio import console_router
    from app.domains.audio import service as audio_service
    from app.domains.audio.schemas import ChannelListRead
    from app.domains.graph.video_readers import load_video_lists
    from app.domains.lighting import router as lighting_router
    from app.domains.video import schemas as video_schemas
    from app.domains.video import service as video_service

    if await db.get(ProductionJob, job_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    sound = []
    for row in await audio_service.list_channel_lists(db, job_id):
        sound.append(
            {
                "list": ChannelListRead.model_validate(row).model_dump(mode="json"),
                "console": console_router._summary(row),
                "fader_map": console_router._fader_map(row),
                "soft_patch": await console_router.get_soft_patch(job_id, row.id, db),
            }
        )
    fixtures = await lighting_router.list_fixtures(job_id, db)
    video_rows = await load_video_lists(db, job_id)
    return {
        "sound": sound,
        "lights": [f.model_dump(mode="json") for f in fixtures],
        "video": {
            "lists": [
                video_schemas.VideoInputListRead.model_validate(v).model_dump(mode="json")
                for v in video_rows
            ],
            "sheets": await video_service.build_video_sheets(db, job_id, video_rows),
        },
    }


@router.get("/mic-switch")
async def mic_switch(
    job_id: UUID,
    token: str = Query(..., description="Share token from POST /jobs/{job_id}/share"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Who takes over which mic in the next song, for the crew view. Read-only, token-scoped.

    Only the running and the next song are returned (see ``micplan.service.crew_switches``): the
    job socket reaches crew too, so the plan itself is never broadcast; the crew view re-reads this
    endpoint when it hears ``micplan.upsert``.
    """
    await _verify_view_token(db, token, job_id)
    if await db.get(ProductionJob, job_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    from app.domains.micplan import service as micplan_service

    return {"lists": await micplan_service.crew_switches(db, job_id)}


@router.get("/mic-plan")
async def mic_plan(
    job_id: UUID,
    token: str = Query(..., description="Share token from POST /jobs/{job_id}/share"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """The accepted mic plan (who is on which mic, per song) for the crew's Mic plan tab.

    Read-only and token-scoped like ``/mic-switch``. The job socket reaches crew too and only ever
    announces ``micplan.upsert`` (ids), so the crew view re-reads this endpoint when it hears that.
    """
    await _verify_view_token(db, token, job_id)
    if await db.get(ProductionJob, job_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    from app.domains.micplan import service as micplan_service

    return {"lists": await micplan_service.crew_plan(db, job_id)}


async def _authorize_asset_binding(db: AsyncSession, token: str, job_id: UUID) -> None:
    claims = await _verify_view_token(db, token, job_id)
    if claims.get("can_bind_assets") is not True:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Share token cannot bind Stockwire assets")


@router.post("/devices/{device_id}/bind-asset", response_model=graph_schemas.GraphDeviceRead)
async def bind_shared_asset(
    job_id: UUID,
    device_id: UUID,
    payload: graph_schemas.AssetBind,
    token: str = Query(..., description="Share token with asset-binding permission"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await _authorize_asset_binding(db, token, job_id)
    return await bind_asset_for_job(db, job_id, device_id, payload, payload.expected_revision)


@router.get("/devices/{device_id}/stockwire-assets")
async def shared_product_assets(
    job_id: UUID,
    device_id: UUID,
    token: str = Query(..., description="Share token with asset-binding permission"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await _authorize_asset_binding(db, token, job_id)
    device = await db.get(GraphDevice, device_id)
    if device is None or device.job_id != job_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Device not found")
    if not device.stockwire_product_id:
        return {"items": []}
    sw = await _catalog_client(db)
    if sw is None:
        return {"items": []}
    try:
        assets = await sw.list_product_devices(device.stockwire_product_id)
        return {
            "items": [
                {key: asset[key] for key in SHARED_ASSET_FIELDS if key in asset} for asset in assets
            ]
        }
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            f"Stockwire upstream error: {type(exc).__name__}: {exc}",
        ) from exc


@router.delete("/devices/{device_id}/asset-binding", response_model=graph_schemas.GraphDeviceRead)
async def unbind_shared_asset(
    job_id: UUID,
    device_id: UUID,
    token: str = Query(..., description="Share token with asset-binding permission"),
    expected_revision: int = Query(..., ge=1),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await _authorize_asset_binding(db, token, job_id)
    return await unbind_asset_for_job(db, job_id, device_id, expected_revision)
