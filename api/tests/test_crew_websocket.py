"""The read-only crew (share) view holds only a view-scoped share token, never a user session,
so the job websocket must admit that token read-only and reject anything else."""

from app.domains.audio.ws import job_ws
from app.domains.auth.security import create_share_token
from tests.live_socket import LiveSocket


async def test_crew_websocket_accepts_view_token_and_rejects_garbage():
    job_id = "11111111-1111-1111-1111-111111111111"
    token = create_share_token(job_id)

    # A valid, view-scoped share token for this job is admitted and stays open.
    admitted = LiveSocket(token=token)
    admitted.start(job_ws, job_id)
    await admitted.send("ping")
    await admitted.finish()
    assert admitted.closed_code is None

    # A token that isn't a valid JWT is closed.
    garbage = LiveSocket(token="not-a-real-token")
    garbage.start(job_ws, job_id)
    await garbage.connection_refused()
    assert garbage.closed_code == 1008

    # A token minted for a *different* job is rejected even if otherwise valid.
    other = create_share_token("22222222-2222-2222-2222-222222222222")
    wrong_job = LiveSocket(token=other)
    wrong_job.start(job_ws, job_id)
    await wrong_job.connection_refused()
    assert wrong_job.closed_code == 1008
