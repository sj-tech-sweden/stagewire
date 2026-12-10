import pytest
from httpx import ASGITransport, AsyncClient

from app.domains.audio.device_specs import (
    _mixer_expansion_connector_groups,
    _stagebox_digital_connector_groups,
    product_connector_groups,
    product_io_specs,
)
from app.domains.stockwire import router as stockwire_router
from app.main import app

BASE = "/api/v1"


def test_connector_groups_read_both_forms_and_ignore_nonsense():
    product = {
        "specs": {
            "inputs": 16,
            "connectors": [
                "SDI",
                {"connector": "XLR3", "direction": "Input", "count": 8, "signal": "audio"},
                {"type": "dante", "direction": "bidirectional"},
                {"connector": "hdmi", "direction": "sideways", "count": "x", "signal": "laser"},
                {"connector": "  "},
                42,
            ],
        }
    }
    assert product_connector_groups(product) == [
        {"connector": "sdi", "direction": "both", "count": 1, "signal": None, "name": None},
        {"connector": "xlr3", "direction": "in", "count": 8, "signal": "audio", "name": None},
        {"connector": "dante", "direction": "both", "count": 1, "signal": None, "name": None},
        {"connector": "hdmi", "direction": "both", "count": 1, "signal": None, "name": None},
    ]
    io = product_io_specs(product)
    assert io["connectors"] == ["sdi", "xlr3", "dante", "hdmi"] and io["inputs"] == 16
    assert (
        product_connector_groups(None) == []
        and product_connector_groups({"specs": {"connectors": "x"}}) == []
    )


def test_power_inlet_is_read_lowercase_or_left_empty():
    assert product_io_specs({"specs": {"power_inlet": " IEC_C13 "}})["power_inlet"] == "iec_c13"
    assert product_io_specs({"specs": {}})["power_inlet"] is None


def test_mixer_expansion_ports_become_input_output_sockets():
    product = {
        "specs": {
            "mixer": {
                "architecture": "digital_bus_pool",
                "expansion_ports": [
                    {"protocol": "dsnake", "max_channels_in": 48, "max_channels_out": 24},
                    {
                        "protocol": "io_card",
                        "max_channels_in": 8,
                        "max_channels_out": 0,
                        "slots": 1,
                    },
                ],
            }
        }
    }
    groups = product_connector_groups(product)
    # dSnake (a network transport) carries data links; io_card is a local audio card -> audio.
    assert groups == [
        {"connector": "dsnake", "direction": "in", "count": 48, "signal": "data", "name": None},
        {"connector": "dsnake", "direction": "out", "count": 24, "signal": "data", "name": None},
        {"connector": "io_card", "direction": "in", "count": 8, "signal": "audio", "name": None},
    ]


def test_stagebox_digital_io_becomes_input_output_sockets():
    product = {
        "specs": {
            "stagebox": {
                "digital_io": [
                    {"protocol": "dante", "channels_in": 64, "channels_out": 64},
                    {"protocol": "avb", "channels_out": 16},
                ]
            }
        }
    }
    groups = product_connector_groups(product)
    assert groups == [
        {"connector": "dante", "direction": "in", "count": 64, "signal": "data", "name": None},
        {"connector": "dante", "direction": "out", "count": 64, "signal": "data", "name": None},
        {"connector": "avb", "direction": "out", "count": 16, "signal": "data", "name": None},
    ]


def test_stagebox_digital_io_name_carries_to_group_label():
    # An optional interface name (e.g. "dSnake", "dSnake Expander") must survive import so an
    # imported product's channels are labelled in the soft patch instead of a bare connector.
    product = {
        "specs": {
            "stagebox": {
                "digital_io": [
                    {"protocol": "dsnake", "channels_in": 32, "channels_out": 16, "name": "dSnake"},
                    {
                        "protocol": "dsnake",
                        "channels_in": 8,
                        "channels_out": 4,
                        "name": "dSnake Expander",
                    },
                ]
            }
        }
    }
    groups = product_connector_groups(product)
    assert groups == [
        {
            "connector": "dsnake",
            "direction": "in",
            "count": 32,
            "signal": "data",
            "name": "dSnake",
        },
        {
            "connector": "dsnake",
            "direction": "out",
            "count": 16,
            "signal": "data",
            "name": "dSnake",
        },
        {
            "connector": "dsnake",
            "direction": "in",
            "count": 8,
            "signal": "data",
            "name": "dSnake Expander",
        },
        {
            "connector": "dsnake",
            "direction": "out",
            "count": 4,
            "signal": "data",
            "name": "dSnake Expander",
        },
    ]


def test_expansion_and_stagebox_groups_combine_with_explicit_connectors():
    product = {
        "specs": {
            "connectors": [{"connector": "xlr3", "direction": "in", "count": 8}],
            "mixer": {"expansion_ports": [{"protocol": "dsnake", "max_channels_in": 48}]},
            "stagebox": {"digital_io": [{"protocol": "dante", "channels_out": 32}]},
        }
    }
    assert product_connector_groups(product) == [
        {"connector": "xlr3", "direction": "in", "count": 8, "signal": None, "name": None},
        {"connector": "dsnake", "direction": "in", "count": 48, "signal": "data", "name": None},
        {"connector": "dante", "direction": "out", "count": 32, "signal": "data", "name": None},
    ]


def test_missing_mixer_or_stagebox_blocks_yield_no_extra_groups():
    assert _mixer_expansion_connector_groups({}) == []
    assert _stagebox_digital_connector_groups({"stagebox": "nope"}) == []
    assert product_connector_groups({"specs": {"mixer": {"expansion_ports": "bad"}}}) == []


@pytest.mark.asyncio
async def test_device_specs_endpoint_returns_the_normalised_product(auth_headers, monkeypatch):
    class Fake:
        async def get_product(self, product_id):
            return {
                "id": product_id,
                "name": "Rack mixer",
                "weight_kg": 9,
                "power_consumption_watts": 120,
                # Stockwire sends decimals as strings; height is the vertical size and is ignored
                "width_cm": "48.30",
                "depth_cm": "40.00",
                "height_cm": "13.30",
                "specs": {
                    "outputs": 8,
                    "power_inlet": "iec_c13",
                    "connectors": [{"connector": "xlr3", "direction": "out", "count": 8}],
                },
            }

    async def fake_client(db):
        return Fake()

    monkeypatch.setattr(stockwire_router, "_stockwire_client", fake_client)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get(f"{BASE}/stockwire/products/77/device-specs", headers=auth_headers)
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["name"] == "Rack mixer" and body["power_inlet"] == "iec_c13"
        assert body["connector_groups"] == [
            {"connector": "xlr3", "direction": "out", "count": 8, "signal": None, "name": None}
        ]
        assert body["weight_kg"] == 9 and body["power_watts"] == 120 and body["outputs"] == 8
        # the plan-view footprint: width and depth, as numbers; the height is the own vertical
        # size (size_z_cm on the device, #269 phase 4)
        assert body["width_cm"] == 48.3 and body["depth_cm"] == 40.0
        assert body["height_cm"] == 13.3


@pytest.mark.asyncio
async def test_product_devices_endpoint_lists_physical_assets(auth_headers, monkeypatch):
    class Fake:
        async def list_product_devices(self, product_id):
            return [
                {"id": "asset-1", "product_id": product_id, "asset_tag": "TAG-1"},
                {"id": "asset-2", "product_id": product_id, "serial_number": "SN-2"},
            ]

    async def fake_client(db):
        return Fake()

    monkeypatch.setattr(stockwire_router, "_catalog_client", fake_client)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get(f"{BASE}/stockwire/products/77/devices", headers=auth_headers)
        assert res.status_code == 200, res.text
        assert res.json()["items"] == [
            {"id": "asset-1", "product_id": "77", "asset_tag": "TAG-1"},
            {"id": "asset-2", "product_id": "77", "serial_number": "SN-2"},
        ]


def test_physical_specs_read_stockwire_strings_and_treat_zero_as_unknown():
    from app.domains.audio.device_specs import product_physical_specs

    # Stockwire returns decimals as strings; 0 means "not filled in".
    got = product_physical_specs({"weight_kg": "5.550", "power_consumption_watts": None})
    assert got["weight_kg"] == 5.55 and got["power_watts"] is None
    assert product_physical_specs({"weight_kg": "0.000"})["weight_kg"] is None


def test_physical_power_falls_back_to_specs_but_top_level_wins():
    from app.domains.audio.device_specs import product_physical_specs

    fixture = {"power_consumption_watts": None, "specs": {"lt_power_w": 16}}
    assert product_physical_specs(fixture)["power_watts"] == 16
    assert product_physical_specs({"specs": {"power_watts": "250"}})["power_watts"] == 250
    both = {"power_consumption_watts": 120, "specs": {"lt_power_w": 16}}
    assert product_physical_specs(both)["power_watts"] == 120


def test_physical_specs_give_the_plot_footprint_and_treat_zero_as_unknown():
    from app.domains.audio.device_specs import product_physical_specs

    got = product_physical_specs({"width_cm": "120.00", "depth_cm": "60", "height_cm": "200"})
    assert got["width_cm"] == 120.0 and got["depth_cm"] == 60.0 and got["height_cm"] == 200.0
    # Stockwire stores 0 for "not filled in": that must not become a 0 cm box
    empty = product_physical_specs({"width_cm": "0.00", "depth_cm": None})
    assert empty["width_cm"] is None and empty["depth_cm"] is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("45.5", 45.5),
        ("45,5", 45.5),  # a decimal comma
        ("120,00", 120.0),
        ("1.234,5", 1234.5),  # thousands point, decimal comma
        ("1,234.5", 1234.5),  # thousands comma, decimal point
        ("1.234.567", 1234567.0),  # one kind repeated is grouping
        ("1 234,5", 1234.5),  # a space groups thousands too
        ("1 234,5", 1234.5),  # non-breaking space
        ("45,5 cm", 45.5),  # a unit after the number is ignored
        ("-3,5", -3.5),
        (12, 12.0),
        (4.5, 4.5),
        ("", None),
        ("abc", None),
        (None, None),
        (True, None),
        (float("nan"), None),
    ],
)
def test_parse_decimal_accepts_point_and_comma(text, expected):
    from app.domains.audio.device_specs import parse_decimal

    assert parse_decimal(text) == expected


def test_physical_specs_read_decimal_commas():
    from app.domains.audio.device_specs import product_physical_specs

    got = product_physical_specs(
        {
            "width_cm": "120,5",
            "depth_cm": "45,5",
            "weight_kg": "5,550",
            "power_consumption_watts": "1.200,5",
        }
    )
    assert got == {
        "weight_kg": 5.55,
        "power_watts": 1200.5,
        "width_cm": 120.5,
        "depth_cm": 45.5,
        "height_cm": None,
    }
    # zero in either spelling is still "unknown"
    assert product_physical_specs({"width_cm": "0,00"})["width_cm"] is None
