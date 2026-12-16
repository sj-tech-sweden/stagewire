"""``POST /jobs/{job_id}/lighting/network-check``: ask one Link to listen to the lighting network.

Its own router (not ``lighting/router.py``): that one mirrors every job write into the graph, and
this request writes nothing. See ``network.py`` for the whole flow.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.domains.audio import service as audio_service
from app.domains.auth.deps import get_current_user, require_editor
from app.domains.lighting import network

router = APIRouter(tags=["lighting"], dependencies=[Depends(get_current_user)])


@router.post("/jobs/{job_id}/lighting/network-check", dependencies=[Depends(require_editor)])
async def request_network_check(
    job_id: uuid.UUID, body: network.NetworkCheckBody, db: AsyncSession = Depends(get_db)
) -> dict:
    """Send the Link a ``lighting.scan``; the report arrives as ``lighting.network.result``.

    Editors only: the request makes a venue laptop send an ArtPoll on the lighting network, which
    is harmless but still an action taken on site (viewers are read-only app-wide).
    """
    from app.domains.sync import presence
    from app.domains.sync import service as sync_service
    from app.domains.sync.schemas import LIGHTING_SCAN_MIN_PROTOCOL
    from app.domains.sync.ws import publish_utility_event

    if await audio_service.get_job(db, job_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Production job not found")
    utility = await sync_service.get_utility(db, body.utility_id)
    if utility is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sync utility not found")
    if not await presence.is_connected(utility.id):
        raise HTTPException(status.HTTP_409_CONFLICT, "The utility is not connected")
    protocol = (utility.capabilities or {}).get("protocol")
    if not isinstance(protocol, int) or protocol < LIGHTING_SCAN_MIN_PROTOCOL:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This Link is too old for the lighting check; update it"
        )
    planned = await network.plan(db, job_id)
    request_id = uuid.uuid4().hex
    await publish_utility_event(
        utility.id,
        {
            "type": "lighting.scan",
            "utility_only": True,
            "payload": {
                "request_id": request_id,
                "job_id": str(job_id),
                "universes": sorted(planned["universes"]),
                "seconds": body.seconds,
                "context": network.sign_context(request_id, job_id, utility.id, body.artnet_base),
            },
        },
    )
    return {
        "request_id": request_id,
        "utility_id": str(utility.id),
        "seconds": body.seconds,
        "artnet_base": body.artnet_base,
    }
