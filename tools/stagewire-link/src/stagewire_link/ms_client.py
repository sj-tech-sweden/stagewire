"""Thin client for Mixing Station Desktop's REST API.

Only channel names and colours are ever written. Faders, gains, mutes, routing
and processing are deliberately outside this utility's reach.

Authentication (from the API's own OpenAPI spec at /openapi.json): POST
/auth/login with {"user", "password"} returns a token; that token is then sent
as the raw value of the ``Authorization`` header (an apiKey scheme, *not*
Basic/Bearer). Without a configured password the API is used unauthenticated.
"""

import logging

import httpx

logger = logging.getLogger(__name__)


class MixingStationClient:
    def __init__(
        self,
        base_url: str,
        client: httpx.AsyncClient | None = None,
        *,
        password: str = "",
        user: str = "admin",
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._password = password
        self._user = user
        self._headers: dict[str, str] = {}
        self._token: str | None = None
        self._client = client or httpx.AsyncClient(base_url=self.base_url, timeout=5.0)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args) -> None:
        await self._client.aclose()

    async def _authenticate(self) -> None:
        if not self._password or self._token is not None:
            return
        response = await self._client.post(
            "/auth/login", json={"user": self._user, "password": self._password}
        )
        if response.status_code >= 400:
            raise PermissionError(
                f"Mixing Station login failed (HTTP {response.status_code}). "
                "Check the API user/password and Global Settings -> Permissions."
            )
        try:
            token = response.json().get("token") or ""
        except ValueError:
            token = ""
        if not token:
            raise PermissionError("Mixing Station login returned no token")
        self._token = token
        # The OpenAPI spec declares an apiKey header named Authorization: the
        # token goes in verbatim, with no "Bearer " prefix.
        self._headers["Authorization"] = token
        logger.info("authenticated with Mixing Station API")

    @staticmethod
    def _value(payload: httpx.Response):
        try:
            data = payload.json()
        except ValueError:
            return payload.text
        if isinstance(data, dict):
            for key in ("val", "value", "result"):
                if key in data:
                    return data[key]
        return data

    async def check(self) -> dict:
        await self._authenticate()
        response = await self._client.get("/app/state", headers=self._headers)
        response.raise_for_status()
        return self._value(response)

    async def console_info(self) -> dict:
        """Return the connected mixer description (name/manufacturer/model)."""
        await self._authenticate()
        response = await self._client.get("/app/mixers/current", headers=self._headers)
        response.raise_for_status()
        value = self._value(response)
        # With Mixing Station running but no mixer selected, this answers 200 with an empty body
        # (or a bare string). That means "no console", not an error; callers read .get() on the
        # result, so anything that is not a description object becomes an empty one.
        return value if isinstance(value, dict) else {}

    async def get_channel(self, index: int) -> dict:
        """Return current name/colour for a 0-based channel index."""
        await self._authenticate()
        result: dict = {"name": "", "color": None}
        for field, key in (("name", "cfg.name"), ("color", "cfg.color")):
            response = await self._client.get(
                f"/console/data/get/ch.{index}.{key}/val", headers=self._headers
            )
            if response.status_code == 200:
                result[field] = self._value(response)
        return result

    async def parameter_tree(self) -> dict[str, list[str]]:
        """Every parameter group the connected console has: ``{"ch.0.headamp": ["gain"], ...}``.

        ``/console/data/paths`` is the console's own index, so it says which features exist on this
        mixer (48V on ``headamp.N`` or ``ch.N.headamp``, how many DCAs/sends) without assuming a
        model. Large (hundreds of groups) and static per mixer: read it once and cache.
        """
        await self._authenticate()
        response = await self._client.get("/console/data/paths", headers=self._headers)
        response.raise_for_status()
        tree: dict[str, list[str]] = {}

        def walk(node: dict, prefix: str) -> None:
            for key, child in (node.get("child") or {}).items():
                walk(child, f"{prefix}.{key}" if prefix else str(key))
            if node.get("val"):
                tree[prefix] = [str(item) for item in node["val"]]

        walk(response.json(), "")
        return tree

    async def get_value(self, path: str):
        """Read any console parameter path (e.g. ch.0.headamp.+48v)."""
        await self._authenticate()
        response = await self._client.get(
            f"/console/data/get/{path}/val", headers=self._headers
        )
        if response.status_code != 200:
            return None
        return self._value(response)

    async def set_value(self, path: str, value, value_format: str) -> None:
        await self._post(f"/console/data/set/{path}/val", value, value_format)

    async def name_constraints(self, path: str) -> tuple[int | None, bool]:
        """``(max length, ascii only)`` the console enforces for the name at ``path``."""
        from .console_names import parse_constraints

        await self._authenticate()
        response = await self._client.get(
            f"/console/data/definitions2/{path}", headers=self._headers
        )
        if response.status_code != 200:
            return None, False
        try:
            return parse_constraints((response.json().get("value") or {}).get("constraints"))
        except ValueError:
            return None, False

    async def preset_scopes(self) -> list[dict]:
        """The parts of a channel a preset can cover: ``[{"name": "EQ", "bit": 16}, ...]``.

        ``bit`` is the mask value (1 << the console's bit position) so a scope is just an OR.
        """
        await self._authenticate()
        response = await self._client.get("/app/presets/scopes", headers=self._headers)
        if response.status_code != 200:
            return []
        try:
            channel = response.json().get("channel") or []
        except ValueError:
            return []
        return [
            {"name": str(item["name"]), "bit": 1 << int(item["bitPos"])}
            for item in channel
            if "name" in item and "bitPos" in item
        ]

    async def parameter_definition(self, path: str) -> dict | None:
        """The console's own description of one parameter (``title``, ``type``, ``unit``, ``min``,
        ``max``, ``delta``), or ``None`` for a path it does not know."""
        await self._authenticate()
        response = await self._client.get(
            f"/console/data/definitions2/{path}", headers=self._headers
        )
        if response.status_code != 200:
            return None
        try:
            value = response.json().get("value")
        except ValueError:
            return None
        return value if isinstance(value, dict) else None

    async def create_channel_preset(self, index: int, scope: int) -> dict:
        """Read one input channel's settings (``{data, scope, channel}``); changes nothing."""
        await self._authenticate()
        response = await self._client.post(
            "/app/presets/channel/create",
            json={"src": {"offset": int(index), "type": 0}, "scope": int(scope)},
            headers=self._headers,
        )
        response.raise_for_status()
        return response.json()

    async def apply_channel_preset(self, blob: dict) -> None:
        """Recall a channel preset. Asynchronous and silent: HTTP 200 does not mean it took, so the
        caller must read the channel back (see presets.differences)."""
        if not isinstance(blob.get("channel"), dict):
            # without a target channel Mixing Station hangs the request until it times out
            raise ValueError("a channel preset needs the channel it applies to")
        await self._authenticate()
        response = await self._client.post(
            "/app/presets/channel/apply", json=blob, headers=self._headers
        )
        response.raise_for_status()

    async def console_information(self) -> dict:
        """Mixing Station's /console/information (channel types, colours, ``dbfsOffset``)."""
        await self._authenticate()
        response = await self._client.get("/console/information", headers=self._headers)
        response.raise_for_status()
        return response.json()

    async def console_layout(self) -> list[dict]:
        """Channel-type offsets from Mixing Station (Input, Aux, Mix, DCA, ...)."""
        return (await self.console_information()).get("channelTypes", [])

    async def routing_enums(self) -> dict[str, int]:
        """Map normalised socket labels to Mixing Station routing enum ids."""
        await self._authenticate()
        response = await self._client.get(
            "/console/data/definitions2/ch.0.routing.srcCfg.0", headers=self._headers
        )
        response.raise_for_status()
        data = response.json()["value"]["enums"]

        def normalise(label: str) -> str:
            label = label.split(" - ", 1)[-1]
            return "".join(ch for ch in label.lower() if ch.isalnum())

        return {
            normalise(item["name"]): int(item["id"])
            for item in data
            if item.get("name") != "None - None"
        }

    async def routing_names(self) -> dict[int, str]:
        """Routing enum id -> the socket label as the console shows it ("dSnake 12")."""
        await self._authenticate()
        response = await self._client.get(
            "/console/data/definitions2/ch.0.routing.srcCfg.0", headers=self._headers
        )
        response.raise_for_status()
        return {
            int(item["id"]): str(item.get("name") or "").split(" - ", 1)[-1]
            for item in response.json()["value"]["enums"]
        }

    @staticmethod
    def normalise_socket(label: str) -> str:
        return "".join(ch for ch in str(label).lower() if ch.isalnum())

    async def set_name(self, index: int, name: str) -> None:
        await self._post(f"/console/data/set/ch.{index}.cfg.name/val", name, "string")

    async def set_color(self, index: int, color_id: int) -> None:
        await self._post(f"/console/data/set/ch.{index}.cfg.color/val", color_id, "int")

    async def _post(self, path: str, value, value_format: str) -> None:
        await self._authenticate()
        # Mixing Station expects an object body, e.g. {"format":"string","value":"Kick"}.
        # A bare JSON value produces HTTP 500 "Expected group key or ({})" and the
        # "An unhandled error occurred" popup in the app.
        response = await self._client.post(
            path,
            json={"format": value_format, "value": value},
            headers=self._headers,
        )
        if response.status_code in (400, 401, 403):
            detail = ""
            try:
                detail = str(response.json().get("errorMsg") or "")
            except ValueError:
                detail = response.text
            if "access denied" in detail.lower() or response.status_code in (401, 403):
                raise PermissionError(
                    f"Mixing Station refused the write ({response.status_code}: {detail}). "
                    "Enable API write access in Global Settings -> Permissions."
                )
            # Validation failures (e.g. GLD's 6-character channel-name limit)
            # are not permission problems: report the console's own message.
            raise ValueError(f"Mixing Station rejected the value: {detail}")
        response.raise_for_status()
        logger.info("wrote %s = %s", path, value)
