"""Offline tests for validation and state semantics."""

import pytest

from mg_under_test.model import (
    members_from_labels, members_from_names, merge_service_ids, next_available_port, state_to_bool,
    validate_address, validate_entities, validate_name,
)


def test_names_and_order():
    entities = ["switch.north", "switch.east", "switch.south", "switch.west"]
    assert members_from_labels(entities, "NORTH\nEAST\nSOUTH\nWEST") == [
        {"entity_id": entity, "name": label}
        for entity, label in zip(entities, ["NORTH", "EAST", "SOUTH", "WEST"], strict=True)
    ]


def test_members_use_home_assistant_friendly_names():
    entities = [
        "switch.meross_ps_1_outlet_1",
        "switch.meross_ps_1_outlet_2",
        "switch.meross_ps_1_outlet_usb",
    ]
    names = ["PS-1-Outlet-1 (MacBook Pro)", "PS-1-Outlet-2 (Printer)", "PS-1-Outlet-USB"]
    assert members_from_names(entities, names) == [
        {"entity_id": entity, "name": name} for entity, name in zip(entities, names, strict=True)
    ]


def test_allow_helpers_and_switches():
    assert validate_entities(["switch.one", "input_boolean.two"]) == ["switch.one", "input_boolean.two"]


def test_allow_onoff_light_with_power_strip_outlets():
    entities = [
        "switch.meross_ps_1_outlet_1",
        "switch.meross_ps_1_outlet_2",
        "switch.meross_ps_1_outlet_3",
        "switch.meross_ps_1_outlet_4",
        "switch.meross_ps_1_outlet_usb",
        "light.meross_power_strip_1_dnd",
    ]
    assert validate_entities(entities) == entities


@pytest.mark.parametrize("entities", [
    ["switch.one"],
    [f"switch.gang_{n}" for n in range(9)],
    ["switch.one", "switch.one"],
    ["switch.one", "fan.two"],
    ["switch.one", "switch.two.more"],
])
def test_reject_invalid_members(entities):
    with pytest.raises(ValueError):
        validate_entities(entities)


def test_allow_duplicate_apple_home_names():
    entities = ["switch.office_meross_outlet", "switch.attic_meross_outlet"]
    assert members_from_names(entities, ["Outlet", "outlet"]) == [
        {"entity_id": entity, "name": name}
        for entity, name in zip(entities, ["Outlet", "outlet"], strict=True)
    ]


@pytest.mark.parametrize("labels", ["Living", "Living\n ", "Living\n" + "x" * 65])
def test_reject_invalid_labels(labels):
    with pytest.raises(ValueError):
        members_from_labels(["switch.one", "switch.two"], labels)


@pytest.mark.parametrize("state, result", [("on", True), ("off", False), ("unknown", None), ("unavailable", None), (None, None)])
def test_states(state, result):
    assert state_to_bool(state) is result


@pytest.mark.parametrize("ip", ["127.0.0.1", "0.0.0.0", "224.0.0.251", "::1", "169.254.1.1", "not-an-ip"])
def test_reject_bad_addresses(ip):
    with pytest.raises(ValueError):
        validate_address(ip)


def test_suggests_a_port_that_is_not_saved_or_busy():
    assert next_available_port(set(), lambda port: True) == 51840
    assert next_available_port({51840}, lambda port: port != 51841) == 51842


def test_no_suggestion_when_every_candidate_is_blocked():
    assert next_available_port(set(), lambda port: False, span=3) is None


def test_valid_address():
    assert validate_address(" 192.168.1.10 ") == "192.168.1.10"


def test_merge_service_ids_keeps_removed_outlets():
    usb = {"service": 20, "on": 21, "name": 22, "configured_name": 27}
    dnd = {"service": 28, "on": 29, "name": 30, "configured_name": 31}
    assert merge_service_ids({"switch.meross_ps_1_outlet_usb": usb}, {"light.meross_power_strip_1_dnd": dnd}) == {
        "switch.meross_ps_1_outlet_usb": usb,
        "light.meross_power_strip_1_dnd": dnd,
    }


def test_valid_name():
    assert validate_name(" Zones ") == "Zones"


@pytest.mark.parametrize("name", ["A", "- -", "abc\nxyz", "x" * 26])
def test_bad_name(name):
    with pytest.raises(ValueError):
        validate_name(name)
