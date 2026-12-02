"""dSnake chains: ordering, cumulative socket offsets, and topology / capacity validation (pure)."""

from app.domains.audio import dsnake


def _box(name, ins, outs, *, uplink=True, expander=True, kind="digital_stagebox", **extra):
    """A stagebox: mic inputs / returns, a dSnake uplink (out port) and an expander (in port)."""
    ports = []
    if ins:
        ports.append(
            {
                "id": "xlr-in",
                "direction": "in",
                "signal": "audio",
                "connector": "xlr3",
                "channels": ins,
            }
        )
    if outs:
        ports.append(
            {
                "id": "xlr-out",
                "direction": "out",
                "signal": "audio",
                "connector": "xlr3",
                "channels": outs,
            }
        )
    if uplink:
        ports.append(
            {"id": "dsnake-out", "direction": "out", "signal": "data", "connector": "dsnake"}
        )
    if expander:
        ports.append(
            {
                "id": "dsnake-in",
                "direction": "in",
                "signal": "data",
                "connector": "dsnake",
                "label": "dSnake Expander",
            }
        )
    return {"id": name, "name": name, "kind": kind, "ports": ports, "attributes": {}, **extra}


def _console(name="GLD", ports=2):
    dports = [
        {
            "id": "dsnake-in",
            "direction": "in",
            "signal": "data",
            "connector": "dsnake",
            "label": "dSnake",
        }
    ]
    if ports > 1:
        dports.append(
            {
                "id": "dsnake-exp-in",
                "direction": "in",
                "signal": "data",
                "connector": "dsnake",
                "label": "dSnake Expander",
            }
        )
    return {"id": name, "name": name, "kind": "mixer", "ports": dports, "attributes": {}}


def _cable(eid, child, parent, parent_port="dsnake-in", child_port="dsnake-out", **attrs):
    """The graph's convention: signal flows from the box (src) to its parent (dst)."""
    return {
        "id": eid,
        "signal": "data",
        "src_device_id": child,
        "src_port": child_port,
        "dst_device_id": parent,
        "dst_port": parent_port,
        "attributes": attrs,
        "cable_label": "",
    }


def _chain_setup():
    devices = [
        _console(),
        _box("AR2412", 24, 12),
        _box("AB168", 16, 8),
        _box("AR84", 8, 4, expander=False),
    ]
    edges = [
        _cable("e1", "AR2412", "GLD"),
        _cable("e2", "AB168", "AR2412"),
        _cable("e3", "AR84", "AB168"),
    ]
    return devices, edges


def test_boxes_are_ordered_along_the_chain_and_offsets_accumulate():
    devices, edges = _chain_setup()
    (chain,) = dsnake.resolve_chains(devices, edges)
    assert [h.name for h in chain.hops] == ["AR2412", "AB168", "AR84"]
    assert [h.depth for h in chain.hops] == [1, 2, 3]
    # each box starts where the one before it ended
    assert [h.in_offset for h in chain.hops] == [0, 24, 40]
    assert [h.out_offset for h in chain.hops] == [0, 12, 20]
    assert (chain.total_in, chain.total_out) == (48, 24)
    ranges = [h.as_dict()["in_range"] for h in chain.hops]
    assert ranges == [{"from": 1, "to": 24}, {"from": 25, "to": 40}, {"from": 41, "to": 48}]


def test_a_socket_resolves_to_its_dsnake_index():
    devices, edges = _chain_setup()
    chains = dsnake.resolve_chains(devices, edges)
    assert dsnake.dsnake_index(chains, "AR2412", 5, "in")["index"] == 5
    assert dsnake.dsnake_index(chains, "AB168", 3, "in")["index"] == 27  # 24 + 3
    assert dsnake.dsnake_index(chains, "AR84", 1, "out")["index"] == 21  # 12 + 8 + 1
    # past the box's own count, or a box that is not in a chain: no index
    assert dsnake.dsnake_index(chains, "AB168", 17, "in") is None
    assert dsnake.dsnake_index(chains, "nobody", 1, "in") is None


def test_each_console_dsnake_port_is_its_own_chain_numbered_from_one():
    devices = [_console(), _box("Main", 24, 12), _box("Second", 16, 8)]
    edges = [
        _cable("e1", "Main", "GLD", "dsnake-in"),
        _cable("e2", "Second", "GLD", "dsnake-exp-in"),
    ]
    chains = {c.root_port: c for c in dsnake.resolve_chains(devices, edges)}
    assert chains["dsnake-in"].hops[0].in_offset == 0
    assert chains["dsnake-exp-in"].hops[0].in_offset == 0  # a second port restarts at 1
    assert dsnake.dsnake_index(chains.values(), "Second", 2, "in") == {
        "index": 2,
        "chain_port": "dsnake-exp-in",
    }


def test_the_drawing_direction_of_a_cable_does_not_matter():
    devices, edges = _chain_setup()
    reversed_edge = {
        **edges[0],
        "src_device_id": "GLD",
        "src_port": "dsnake-in",
        "dst_device_id": "AR2412",
        "dst_port": "dsnake-out",
    }
    (chain,) = dsnake.resolve_chains(devices, [reversed_edge, *edges[1:]])
    assert [h.name for h in chain.hops] == ["AR2412", "AB168", "AR84"]


def test_a_personal_monitor_is_an_endpoint_that_adds_no_sockets():
    monitor_port = {
        "id": "monitor",
        "direction": "in",
        "signal": "data",
        "connector": "dsnake",
        "label": "Monitor",
        "role": "monitor",
    }
    ar = _box("AR2412", 24, 12)
    ar["ports"].append(monitor_port)
    me = _box("ME-1", 0, 0, expander=False, kind="other")
    devices = [_console(), ar, _box("AB168", 16, 8), me]
    edges = [
        _cable("e1", "AR2412", "GLD"),
        _cable("e2", "ME-1", "AR2412", parent_port="monitor"),
        _cable("e3", "AB168", "AR2412"),
    ]
    (chain,) = dsnake.resolve_chains(devices, edges)
    assert [m.name for m in chain.monitors] == ["ME-1"]
    assert [h.name for h in chain.hops] == ["AR2412", "AB168"]
    assert chain.hops[1].in_offset == 24  # the ME took nothing from the stream


def test_a_loop_cannot_hang_the_resolver_and_is_reported():
    a, b = _box("A", 8, 4), _box("B", 8, 4)
    edges = [_cable("e1", "A", "B"), _cable("e2", "B", "A")]
    assert dsnake.resolve_chains([a, b], edges) == []  # no console, no chain, and it terminates
    codes = {i.code for i in dsnake.validate([a, b], edges)}
    assert "dsnake_loop" in codes


def test_a_loop_that_hangs_off_the_console_chain_still_terminates_and_is_reported():
    a, b = _box("A", 8, 4), _box("B", 8, 4)
    a["ports"].append(
        {"id": "dsnake-out-2", "direction": "out", "signal": "data", "connector": "dsnake"}
    )
    devices = [_console(), a, b]
    edges = [
        _cable("e1", "A", "GLD"),
        _cable("e2", "A", "B", child_port="dsnake-out-2"),  # A also plugs up into B...
        _cable("e3", "B", "A"),  # ...and B plugs up into A: a ring
    ]
    chains = dsnake.resolve_chains(devices, edges)
    assert all(len({h.device_id for h in c.hops}) == len(c.hops) for c in chains)
    assert "dsnake_loop" in {i.code for i in dsnake.validate(devices, edges)}


def test_a_dsnake_port_takes_exactly_one_cable():
    devices = [_console(), _box("A", 8, 4), _box("B", 8, 4)]
    edges = [_cable("e1", "A", "GLD"), _cable("e2", "B", "GLD")]  # both on the same console port
    issues = [i for i in dsnake.validate(devices, edges) if i.code == "dsnake_port_in_use"]
    assert issues and all(i.severity == "error" for i in issues)
    assert {i.edge_id for i in issues} == {"e1", "e2"}


def test_dsnake_cannot_go_through_a_network_switch():
    switch = {
        "id": "SW",
        "name": "Switch",
        "kind": "network",
        "ports": [{"id": "p1", "direction": "in", "signal": "data", "connector": "ethercon"}],
        "attributes": {},
    }
    devices = [_console(), _box("A", 8, 4), switch]
    edges = [_cable("e1", "A", "SW", parent_port="p1")]
    issue = next(i for i in dsnake.validate(devices, edges) if i.code == "dsnake_inline_switch")
    assert issue.severity == "error" and issue.device_id == "SW"


def test_explicit_roles_must_pair_uplink_with_downlink():
    a, b = _box("A", 8, 4), _box("B", 8, 4)
    a["ports"][-2]["role"] = "uplink"  # dsnake-out
    b["ports"][-2]["role"] = "uplink"  # B's uplink used as a parent port below
    edges = [_cable("e1", "A", "B", parent_port="dsnake-out")]
    assert "dsnake_role_mismatch" in {i.code for i in dsnake.validate([a, b], edges)}
    # an uplink port is not an expander: nothing can be chained behind it
    c = _console()
    only_uplink = _box("C", 8, 4)
    only_uplink["ports"][-2]["role"] = "uplink"
    edges = [_cable("e2", "A", "C", parent_port="dsnake-out"), _cable("e3", "C", "GLD")]
    codes = {i.code for i in dsnake.validate([c, a, only_uplink], edges)}
    assert "dsnake_no_expander" in codes or "dsnake_role_mismatch" in codes


def test_over_capacity_warns_but_never_blocks_and_a_console_can_raise_its_limit():
    devices, edges = _chain_setup()  # 48 in / 24 out on one chain
    warnings = {i.code: i for i in dsnake.validate(devices, edges)}
    assert warnings["dsnake_capacity_in"].severity == "warning"  # 48 > the default 40
    assert warnings["dsnake_capacity_out"].severity == "warning"  # 24 > the default 20
    raised = {
        "GLD": dsnake.limits_for(
            [{"protocol": "dsnake", "max_channels_in": 48, "max_channels_out": 24}]
        )
    }
    assert not [
        i for i in dsnake.validate(devices, edges, raised) if i.code.startswith("dsnake_capacity")
    ]


def test_limits_come_from_the_console_else_the_default():
    assert dsnake.limits_for(None) == (40, 20, "default")
    assert dsnake.limits_for([{"protocol": "aes50", "max_channels_in": 96}]) == (40, 20, "default")
    assert dsnake.limits_for(
        [{"protocol": "dsnake", "max_channels_in": 48, "max_channels_out": 24}]
    ) == (
        48,
        24,
        "console",
    )


def test_a_hop_over_100_metres_warns_and_a_nonsense_length_is_an_error():
    devices = [_console(), _box("A", 8, 4)]

    def issues(length):
        return {
            i.code: i for i in dsnake.validate(devices, [_cable("e1", "A", "GLD", length_m=length)])
        }

    assert "dsnake_cable_length" not in issues(100)
    assert issues(120)["dsnake_cable_length"].severity == "warning"
    assert issues("long")["dsnake_bad_length"].severity == "error"
    assert issues(-3)["dsnake_bad_length"].severity == "error"
    assert issues(True)["dsnake_bad_length"].severity == "error"


def test_a_new_cable_is_only_blamed_for_what_it_adds():
    devices = [_console(), _box("A", 8, 4), _box("B", 8, 4)]
    existing = [_cable("e1", "A", "GLD")]
    # B on the same console port: the new cable adds a port_in_use problem
    clash = dsnake.new_edge_issues(devices, existing, _cable("x", "B", "GLD"))
    assert "dsnake_port_in_use" in {i.code for i in clash}
    # B on the console's other port is fine and adds nothing
    assert dsnake.new_edge_issues(devices, existing, _cable("x", "B", "GLD", "dsnake-exp-in")) == []


def test_io_counts_ignore_the_link_itself():
    box = _box("AR2412", 24, 12)
    assert dsnake.io_counts(box) == (24, 12)  # the dSnake ports are not sockets
    assert dsnake.io_counts({"ports": []}) == (0, 0)


def test_a_box_defined_only_by_dsnake_counts_adds_them_to_the_stream():
    # no XLR rows: the uplink link's channels are the box's inputs and outputs
    only_link = {
        "id": "AR",
        "name": "AR",
        "kind": "digital_stagebox",
        "attributes": {},
        "ports": [
            {"id": "i", "direction": "in", "connector": "dsnake", "channels": 24, "role": "uplink"},
            {
                "id": "o",
                "direction": "out",
                "connector": "dsnake",
                "channels": 12,
                "role": "uplink",
            },
            {
                "id": "x",
                "direction": "in",
                "connector": "dsnake",
                "channels": 8,
                "role": "downlink",
            },
        ],
    }
    assert dsnake.io_counts(only_link) == (24, 12)  # the expander link adds nothing of its own
    assert dsnake.has_own_sockets(only_link) is False
    # a box that has its own sockets counts those and ignores its links' numbers
    assert dsnake.io_counts(_box("AR2412", 24, 12)) == (24, 12)
    assert dsnake.has_own_sockets(_box("AR2412", 24, 12)) is True
