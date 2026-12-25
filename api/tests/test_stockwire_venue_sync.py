"""Stockwire venue links and job field sync (#293), against a fake stockwire-rental server.

The fake (``FakeRental``) is an ``httpx.MockTransport`` installed as
``StockwireClient.default_transport``, so every client the routes build talks to it. It keeps
rental jobs, venues and persons in dicts and records each write, so the tests can check what
Stagewire sent as well as what it stored.
"""

import base64
import hashlib
import hmac
import json
import re
import time
import uuid

import httpx
import pytest
from httpx import ASGITransport, AsyncClient

from app.core import db as db_mod
from app.core.config import get_settings
from app.domains.stockwire import router as stockwire_router
from app.domains.stockwire.client import StockwireClient
from app.domains.stockwire.config import save_deeplink_secret, save_integration_config
from app.domains.stockwire.deeplink import VENUE_LINKS_SCOPE, sign_deeplink
from app.main import app

BASE = "/api/v1"
SECRET = "venue-sync-secret"


class FakeRental:
    """Just enough of stockwire-rental's jobs/venues/persons API."""

    def __init__(self) -> None:
        self.jobs: dict[int, dict] = {}
        self.venues: dict[int, dict] = {}
        self.persons: dict[int, dict] = {}
        self.writes: list[tuple[str, str, dict]] = []
        self.venue_lists = 0
        # Ids unique across the test session: the database (and the venue links in it) is shared.
        self._next = uuid.uuid4().int % 10**9 * 1000

    def new_id(self) -> int:
        self._next += 1
        return self._next

    def add_venue(self, name: str, **extra) -> int:
        vid = self.new_id()
        self.venues[vid] = {"id": vid, "name": name, **extra}
        return vid

    def add_job(self, **fields) -> int:
        jid = self.new_id()
        self.jobs[jid] = {"id": jid, "job_code": f"J{jid}", "status": "draft", **fields}
        return jid

    def _job_write(self, job: dict, body: dict) -> None:
        job.update(body)
        if body.get("venue_id") is not None:
            job["venue_name"] = self.venues[int(body["venue_id"])]["name"]

    def handle(self, request: httpx.Request) -> httpx.Response:
        path, method = request.url.path, request.method
        body = json.loads(request.content) if request.content else {}
        if method in ("POST", "PUT"):
            self.writes.append((method, path, body))
        if m := re.fullmatch(r"/api/v1/jobs/(\d+)", path):
            job = self.jobs.get(int(m[1]))
            if job is None:
                return httpx.Response(404, json={"detail": "Job not found"})
            if method == "PUT":
                self._job_write(job, body)
            return httpx.Response(200, json=job)
        if path == "/api/v1/jobs" and method == "POST":
            job = {"id": self.new_id(), "status": "draft"}
            self._job_write(job, body)
            self.jobs[job["id"]] = job
            return httpx.Response(200, json=job)
        if path == "/api/v1/venues" and method == "GET":
            self.venue_lists += 1
            term = (request.url.params.get("search") or "").casefold()
            items = [v for v in self.venues.values() if term in v["name"].casefold()]
            return httpx.Response(
                200, json={"items": items, "total": len(items), "has_more": False}
            )
        if path == "/api/v1/venues" and method == "POST":
            vid = self.add_venue(body["name"])
            return httpx.Response(200, json=self.venues[vid])
        if m := re.fullmatch(r"/api/v1/venues/(\d+)", path):
            venue = self.venues.get(int(m[1]))
            return httpx.Response(200, json=venue) if venue else httpx.Response(404)
        if m := re.fullmatch(r"/api/v1/persons/(\d+)", path):
            person = self.persons.get(int(m[1]))
            return httpx.Response(200, json=person) if person else httpx.Response(404)
        return httpx.Response(404, json={"detail": f"fake has no {method} {path}"})


@pytest.fixture
async def rental(monkeypatch):
    fake = FakeRental()
    monkeypatch.setattr(StockwireClient, "default_transport", httpx.MockTransport(fake.handle))
    events: list[tuple[str, str, dict]] = []

    async def record(job_id, event_type, payload):
        data = payload.model_dump(mode="json") if hasattr(payload, "model_dump") else payload
        events.append((str(job_id), event_type, data))

    monkeypatch.setattr(stockwire_router, "publish_job_event", record)
    fake.events = events
    async with db_mod.SessionLocal() as db:
        await save_integration_config(
            db, enabled=True, base_url="http://rental.test", api_key="k", public_url=""
        )
        await save_deeplink_secret(db, SECRET)
    return fake


def _client(headers):
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test", headers=headers)


def _unique(name: str) -> str:
    return f"{name} {uuid.uuid4().hex[:8]}"


async def _venue(ac, name: str) -> str:
    resp = await ac.post(f"{BASE}/venues", json={"name": name})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def _job(ac, **fields) -> dict:
    resp = await ac.post(f"{BASE}/jobs", json={"title": "Show", **fields})
    assert resp.status_code == 201, resp.text
    return resp.json()


@pytest.mark.asyncio
async def test_stagewire_job_sends_mapped_venue_and_only_the_first_job_asks(auth_headers, rental):
    """Stagewire -> rental: ask once (same-name suggestion), remember, send venue_id after."""
    async with _client(auth_headers) as ac:
        name = _unique("Cirkus")
        rental_venue = rental.add_venue(name.upper())  # same name, other case
        rental.add_venue(_unique("Other"))
        venue_id = await _venue(ac, name)
        first = await _job(ac, venue_id=venue_id, company_name="Acme", location_in_venue="Hall B")

        # The first job asks: the venue is not linked, the same-name rental venue is suggested.
        match = (await ac.get(f"{BASE}/stockwire/venues/{venue_id}/match")).json()
        assert match == {
            "stockwire_venue_id": None,
            "matches": [{"id": str(rental_venue), "name": name.upper(), "city": ""}],
        }
        linked = await ac.put(
            f"{BASE}/stockwire/venues/{venue_id}/link",
            json={"stockwire_venue_id": str(rental_venue)},
        )
        assert linked.json()["stockwire_venue_id"] == str(rental_venue)

        resp = await ac.post(f"{BASE}/stockwire/jobs/{first['id']}/link", json={})
        assert resp.json()["created"] is True and resp.json()["venue_question"] is None
        method, _, sent = rental.writes[-1]
        assert method == "POST" and sent["venue_id"] == rental_venue
        assert sent["company_name"] == "Acme" and sent["location_in_venue"] == "Hall B"
        assert sent["external_source"] == "stagewire"
        assert sent["external_reference"] == first["id"]

        # The second job at the venue does not ask, and goes over with the venue too.
        second = await _job(ac, venue_id=venue_id)
        match = (await ac.get(f"{BASE}/stockwire/venues/{venue_id}/match")).json()
        assert match["stockwire_venue_id"] == str(rental_venue)
        await ac.post(f"{BASE}/stockwire/jobs/{second['id']}/link", json={})
        assert rental.writes[-1][2]["venue_id"] == rental_venue

        # "Create it": a new rental venue with the Stagewire venue's name, remembered.
        other_name = _unique("Pop-up")
        other = await _venue(ac, other_name)
        made = await ac.put(f"{BASE}/stockwire/venues/{other}/link", json={"create": True})
        made_id = made.json()["stockwire_venue_id"]
        assert rental.venues[int(made_id)]["name"] == other_name

        # Settings lists the links with the rental names; unlink forgets one.
        links = (await ac.get(f"{BASE}/stockwire/venue-links")).json()
        mine = {row["venue_id"]: row for row in links}
        assert mine[venue_id]["stockwire_venue_name"] == name.upper()
        assert (await ac.delete(f"{BASE}/stockwire/venue-links/{other}")).status_code == 204
        venue = (await ac.get(f"{BASE}/venues/{other}")).json()
        assert venue["stockwire_venue_id"] is None


@pytest.mark.asyncio
async def test_rental_job_venue_is_asked_once_then_followed_by_link_and_deeplink(
    auth_headers, rental
):
    """Rental -> Stagewire: rental-owned fields come over, the venue is asked once."""
    async with _client(auth_headers) as ac:
        name = _unique("Arena")
        rental_venue = rental.add_venue(name, city="Malmö", phone="+46 40 123")
        rental.persons[7] = {"id": 7, "first_name": "Kim", "last_name": "Berg"}
        rental_job = rental.add_job(
            description="Rental title",
            venue_id=rental_venue,
            venue_name=name,
            start_date="2027-03-01",
            end_date="2027-03-03",
            company_name="Big Customer AB",
            contact_person_id=7,
            location_in_venue="Main stage",
            status="confirmed",
        )
        stagewire_venue = await _venue(ac, name.lower())
        job = await _job(ac, title="Stagewire title", notes="Bring spares")

        resp = (
            await ac.post(
                f"{BASE}/stockwire/jobs/{job['id']}/link",
                json={"stockwire_job_id": str(rental_job)},
            )
        ).json()
        # Ownership applies at once: Stagewire's title/notes go over...
        pushed = rental.jobs[rental_job]
        assert pushed["description"] == "Stagewire title" and pushed["notes"] == "Bring spares"
        assert pushed["external_reference"] == job["id"]
        # ...and the rental-owned fields come back, with the venue asked about.
        assert resp["venue_question"] == {
            "stockwire_venue_id": str(rental_venue),
            "name": name,
            "candidates": [{"id": stagewire_venue, "name": name.lower()}],
        }
        got = (await ac.get(f"{BASE}/jobs/{job['id']}")).json()
        assert got["start_date"] == "2027-03-01" and got["end_date"] == "2027-03-03"
        assert got["company_name"] == "Big Customer AB" and got["contact_name"] == "Kim Berg"
        assert got["location_in_venue"] == "Main stage"
        assert got["stockwire_status"] == "confirmed"
        assert got["venue_id"] is None and got["venue_name"] == name
        assert rental.events[-1][1] == "stockwire.job.upsert"

        answered = await ac.post(
            f"{BASE}/stockwire/jobs/{job['id']}/venue", json={"venue_id": stagewire_venue}
        )
        assert answered.json()["job"]["venue_id"] == stagewire_venue
        assert answered.json()["job"]["venue_name"] == name.lower()
        details = (await ac.get(f"{BASE}/stockwire/jobs/{job['id']}/venue-details")).json()
        assert details["city"] == "Malmö" and details["phone"] == "+46 40 123"

        # Refreshing again asks nothing: the answer is remembered.
        again = (await ac.post(f"{BASE}/stockwire/jobs/{job['id']}/refresh")).json()
        assert again["venue_question"] is None

        # A deeplink from another rental job at the same venue maps it straight away.
        other_job = rental.add_job(description="Second show", venue_id=rental_venue)
        token = sign_deeplink(SECRET, src="stockwire", job_id=str(other_job), instance_id="x")
        opened = await ac.get(
            f"{BASE}/stockwire/deeplink/job", params={"token": token}, follow_redirects=False
        )
        assert opened.status_code in (302, 307), opened.text
        new_id = opened.headers["location"].rsplit("/", 1)[-1]
        new_job = (await ac.get(f"{BASE}/jobs/{new_id}")).json()
        assert new_job["venue_id"] == stagewire_venue and new_job["title"] == "Second show"
        assert rental.jobs[other_job]["external_reference"] == new_id
        refreshed = (await ac.post(f"{BASE}/stockwire/jobs/{new_id}/refresh")).json()
        assert refreshed["venue_question"] is None


@pytest.mark.asyncio
async def test_linked_job_ownership_push_and_refresh(auth_headers, rental):
    """Title/notes push to rental; rental-owned fields refuse edits and refresh on open."""
    async with _client(auth_headers) as ac:
        rental_job = rental.add_job(start_date="2027-05-01", end_date="2027-05-02")
        job = await _job(ac)
        await ac.post(
            f"{BASE}/stockwire/jobs/{job['id']}/link", json={"stockwire_job_id": str(rental_job)}
        )
        api = f"{BASE}/jobs/{job['id']}"

        assert (await ac.patch(api, json={"title": "New title"})).status_code == 200
        assert rental.writes[-1] == (
            "PUT",
            f"/api/v1/jobs/{rental_job}",
            {"description": "New title"},
        )

        refused = await ac.patch(api, json={"start_date": "2027-06-01"})
        assert refused.status_code == 409
        # the dialog saves the whole form: unchanged read-only values pass
        same = await ac.patch(api, json={"start_date": "2027-05-01", "company_name": ""})
        assert same.status_code == 200
        venue_id = await _venue(ac, _unique("Locked"))
        locked = await ac.put(f"{api}/venue", json={"venue_id": venue_id})
        assert locked.status_code == 409

        # A change made in stockwire-rental arrives when the job is opened.
        rental.jobs[rental_job].update(status="cancelled", company_name="Late Customer")
        rental.events.clear()
        resp = (await ac.post(f"{BASE}/stockwire/jobs/{job['id']}/refresh")).json()
        assert resp["changed"] is True
        got = (await ac.get(api)).json()
        assert got["stockwire_status"] == "cancelled" and got["company_name"] == "Late Customer"
        assert [e[1] for e in rental.events] == ["stockwire.job.upsert"]
        assert rental.events[0][2]["stockwire_status"] == "cancelled"
        # nothing changed: no event
        rental.events.clear()
        resp = (await ac.post(f"{BASE}/stockwire/jobs/{job['id']}/refresh")).json()
        assert resp["changed"] is False and rental.events == []


@pytest.mark.asyncio
async def test_venue_name_is_the_linked_venues_name(auth_headers):
    """A linked venue owns venue_name: no other value can be written, and a rename follows."""
    async with _client(auth_headers) as ac:
        venue_id = await _venue(ac, _unique("Old hall"))
        job = await _job(ac, venue_id=venue_id)
        api = f"{BASE}/jobs/{job['id']}"
        assert (await ac.patch(api, json={"venue_name": "Typed"})).status_code == 409
        new_name = _unique("New hall")
        await ac.patch(f"{BASE}/venues/{venue_id}", json={"name": new_name})
        assert (await ac.get(api)).json()["venue_name"] == new_name
        # free text again once the venue is unlinked
        await ac.put(f"{api}/venue", json={"venue_id": None})
        assert (await ac.patch(api, json={"venue_name": "A field"})).json()["venue_name"] == (
            "A field"
        )


def _scoped_token(secret: str = SECRET, src: str = "stockwire", scope: str = "venue-links") -> str:
    """What stockwire-rental's server signs: a scope instead of a job id."""
    payload = json.dumps({"src": src, "scope": scope, "ts": int(time.time()), "ttl": 300}).encode()
    signature = hmac.new(secret.encode(), payload, hashlib.sha256).digest()
    return ".".join(
        base64.urlsafe_b64encode(part).rstrip(b"=").decode() for part in (payload, signature)
    )


async def test_rental_reads_which_venues_are_linked(auth_headers, rental):
    # Covers: a linked venue is listed with its page, an unlinked one is not, unlinking removes it,
    # and only a venue-links token gets in (not a job deeplink, another scope, source or secret).
    path = f"{BASE}/stockwire/deeplink/venues"
    assert VENUE_LINKS_SCOPE == "venue-links"  # stockwire-rental signs the same word

    async with _client(auth_headers) as ac, _client({}) as rental_server:
        linked_name, other_name = _unique("Arena"), _unique("Club")
        venue_id = await _venue(ac, linked_name)
        await _venue(ac, other_name)
        rental_id = str(rental.add_venue(linked_name))
        res = await ac.put(
            f"{BASE}/stockwire/venues/{venue_id}/link", json={"stockwire_venue_id": rental_id}
        )
        assert res.status_code == 200, res.text

        async def ask(token: str) -> httpx.Response:
            return await rental_server.get(path, headers={"Authorization": f"Bearer {token}"})

        res = await ask(_scoped_token())
        assert res.status_code == 200, res.text
        web = get_settings().effective_frontend_base_url.rstrip("/")
        assert {
            "stockwire_venue_id": rental_id,
            "name": linked_name,
            "url": f"{web}/venues/{venue_id}/base-rig",
        } in res.json()
        assert other_name not in [row["name"] for row in res.json()]

        job_token = sign_deeplink(SECRET, src="stockwire", job_id="1", instance_id="x")
        for bad in (
            "",
            "garbage",
            job_token,
            _scoped_token(secret="wrong"),
            _scoped_token(src="stagewire"),
            _scoped_token(scope="other"),
        ):
            assert (await ask(bad)).status_code == 401, bad
        assert (await rental_server.get(path)).status_code == 401
        # ... and a venue-links token does not open (or create) a job.
        res = await rental_server.get(
            f"{BASE}/stockwire/deeplink/job", params={"token": _scoped_token()}
        )
        assert res.status_code == 400, res.text

        res = await ac.delete(f"{BASE}/stockwire/venue-links/{venue_id}")
        assert res.status_code == 204, res.text
        rows = (await ask(_scoped_token())).json()
        assert rental_id not in [row["stockwire_venue_id"] for row in rows]
