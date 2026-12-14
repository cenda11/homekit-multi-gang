"""Real HAP-python tests. Install HAP-python==5.2.0 to enable this module."""

import asyncio
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest

pytest.importorskip("pyhap")

from mg_under_test.accessory import MultiGangAccessory, MultiGangDriver, PrivatePairingBridge
from pyhap.characteristic import CharacteristicError
from pyhap.loader import get_loader

MEMBERS = [{"entity_id": f"switch.{name.lower()}", "name": name} for name in ("NORTH", "EAST", "SOUTH", "WEST")]


@pytest.fixture
def setup_group(tmp_path):
    loop = asyncio.new_event_loop()
    writes = []

    def build(write=None, members=None, service_ids=None):
        driver = MultiGangDriver(loop=loop, address="127.0.0.1", port=51840,
                                persist_file=str(tmp_path / "test.hap"), loader=get_loader(), advertise=False)
        bridge = PrivatePairingBridge(driver, "Zones")
        kwargs = {"service_ids": service_ids} if service_ids is not None else {}
        group = MultiGangAccessory(driver, "Zones", "test-serial", MEMBERS if members is None else members,
                                   write or (lambda e, v: writes.append((e, v))), **kwargs)
        driver.group = group
        bridge.add_accessory(group)
        driver.add_accessory(bridge)
        return driver, group

    yield build, writes
    loop.close()


def test_bridge_exposes_a_setup_uri(setup_group):
    build, _ = setup_group
    driver, _ = build()
    uri = driver.accessory.xhm_uri()
    assert uri.startswith("X-HM://")
    assert driver.state.setup_id in uri


def test_pairing_qr_matches_the_home_assistant_notification():
    pytest.importorskip("pyqrcode")
    from mg_under_test.pairing import pairing_notification, pairing_qr_svg

    svg = pairing_qr_svg("X-HM://00ABC1234SETUP")
    assert b"<svg" in svg
    message = pairing_notification("Meross-Power-Strip-2", "027-31-332", "entry", "secret")
    assert "### 027-31-332" in message
    assert "![image](/api/homekit_multi_gang/pairingqr?entry-secret)" in message
    assert "Meross-Power-Strip-2" in message
    assert " MG" not in message


def test_one_accessory_four_services(setup_group):
    build, _ = setup_group
    driver, group = build()
    for member in MEMBERS:
        group.sync(member["entity_id"], False, notify=False)
    payload = driver.get_accessories()["accessories"]
    assert len(payload) == 2  # One bridge plus exactly one child accessory.
    assert payload[1]["aid"] == 2
    services = [service for service in payload[1]["services"] if service["type"] == "49"]
    assert len(services) == 4
    assert len({service["iid"] for service in services}) == 4
    assert [next(c["value"] for c in s["characteristics"] if c["type"] == "23") for s in services] == [m["name"] for m in MEMBERS]


def test_independent_client_writes_and_server_sync(setup_group):
    build, writes = setup_group
    _, group = build()
    for member in MEMBERS:
        group.sync(member["entity_id"], False, notify=False)
    group.on_chars["switch.north"].client_update_value(True)
    assert writes == [("switch.north", True)]
    assert group.on_chars["switch.east"].value is False
    group.sync("switch.east", True)
    assert group.on_chars["switch.east"].value is True
    assert writes == [("switch.north", True)]  # Server sync must not loop.


def test_unavailable_reported_separately(setup_group):
    build, _ = setup_group
    driver, group = build()
    group.sync("switch.north", True, notify=False)
    group.sync("switch.east", None, notify=False)
    ids = [f"2.{group.iid_manager.get_iid(group.on_chars[name])}" for name in ("switch.north", "switch.east")]
    result = driver.get_characteristics(ids)["characteristics"]
    assert result[0]["status"] == 0 and result[0]["value"] is True
    assert result[1]["status"] == -70402 and "value" not in result[1]


def test_failed_write_reverts_to_last_known(setup_group):
    build, _ = setup_group

    def reject(_entity, _value):
        raise RuntimeError("unavailable")

    _, group = build(reject)
    group.sync("switch.north", True, notify=False)
    group.sync("switch.north", None, notify=False)
    with pytest.raises(CharacteristicError):
        group.on_chars["switch.north"].client_update_value(False)
    assert group.on_chars["switch.north"].value is True


def test_identity_persists_with_same_order(setup_group):
    build, _ = setup_group
    first_driver, first = build()
    second_driver, second = build()
    assert first_driver.state.mac == second_driver.state.mac
    assert [first.iid_manager.get_iid(c) for c in first.on_chars.values()] == [second.iid_manager.get_iid(c) for c in second.on_chars.values()]


def test_apple_home_labels_and_legacy_iids(setup_group):
    """The new labels must not move existing switch or Name characteristic IDs."""
    build, _ = setup_group
    driver, group = build()
    assert group.set_labels_published(True)
    accessory = driver.get_accessories()["accessories"][1]
    assert accessory["aid"] == 2
    services = [s for s in accessory["services"] if s["type"] == "49"]
    assert len(services) == 4
    # v0.1.1 assigns three IIDs per Switch: service, On, then Name.
    legacy = [(8, 9, 10), (11, 12, 13), (14, 15, 16), (17, 18, 19)]
    configured_ids = set()
    for service, expected, member in zip(services, legacy, MEMBERS, strict=True):
        chars = {c["type"]: c for c in service["characteristics"]}
        assert (service["iid"], chars["25"]["iid"], chars["23"]["iid"]) == expected
        assert chars["23"]["value"] == chars["E3"]["value"] == member["name"]
        configured_ids.add(chars["E3"]["iid"])
    assert len(configured_ids) == 4
    assert min(configured_ids) > legacy[-1][-1]

def _switches(driver):
    return [
        s for s in driver.get_accessories()["accessories"][1]["services"]
        if s["type"] == "49"
    ]


def _ids(services):
    return [(s["iid"], tuple(c["iid"] for c in s["characteristics"] if c["type"] != "E3")) for s in services]


def _has_labels(services):
    return [any(c["type"] == "E3" for c in s["characteristics"]) for s in services]


def _start(driver):
    driver.http_server.async_start = AsyncMock()
    driver.http_server.async_stop = Mock()
    driver.async_persist = Mock()
    driver.async_update_advertisement = Mock()
    driver.loop.run_until_complete(driver.async_start())


def _pair(driver):
    identifier = str(uuid4()).encode()
    assert driver.pair(identifier, bytes(range(32)), b"\x01")
    return next(iter(driver.state.paired_clients))


def test_publish_once_after_paired_read_and_keep_switch_ids(setup_group):
    build, writes = setup_group
    driver, group = build()
    driver.label_settle_seconds = 0
    _start(driver)
    try:
        old = _switches(driver)
        assert _has_labels(old) == [False] * 4
        assert driver._label_timer is None
        _pair(driver)
        assert driver._label_timer is None
        _ = driver.accessories_hash
        assert driver._label_timer is None
        before = driver.state.config_version
        assert _has_labels(_switches(driver)) == [False] * 4
        timer = driver._label_timer
        assert timer is not None
        assert _has_labels(_switches(driver)) == [False] * 4
        assert driver._label_timer is timer
        driver.loop.run_until_complete(asyncio.sleep(0))
        new = _switches(driver)
        assert _has_labels(new) == [True] * 4
        assert _ids(new) == _ids(old)
        assert driver.state.config_version == before + 1
        assert driver.state.paired
        driver.async_update_advertisement.assert_called_once()
        for member, service in zip(MEMBERS, new, strict=True):
            on = next(c for c in service["characteristics"] if c["type"] == "25")["iid"]
            group.sync(member["entity_id"], False, notify=False)
            group.iid_manager.get_obj(on).client_update_value(True)
        assert writes == [(m["entity_id"], True) for m in MEMBERS]
        driver.loop.run_until_complete(asyncio.sleep(0))
        assert driver.state.config_version == before + 1
    finally:
        driver.loop.run_until_complete(driver.async_stop())


def test_existing_pairing_keeps_labels_and_schema_on_restart(setup_group):
    build, _ = setup_group
    old, old_group = build()
    _pair(old)
    old_group.set_labels_published(True)
    old.state.set_accessories_hash(old.accessories_hash)
    expected = _switches(old)
    old.persist()
    old.loop.run_until_complete(asyncio.sleep(0))
    new, _ = build()
    _start(new)
    try:
        assert new.state.paired_clients == old.state.paired_clients
        assert new.state.mac == old.state.mac
        assert new.state.config_version == old.state.config_version
        assert _switches(new) == expected
        assert new._label_timer is None
    finally:
        new.loop.run_until_complete(new.async_stop())


def test_last_unpair_resets_label_schema_for_next_setup(setup_group):
    build, _ = setup_group
    driver, group = build()
    driver.label_settle_seconds = 0
    _start(driver)
    try:
        identifier = _pair(driver)
        _switches(driver)
        driver.loop.run_until_complete(asyncio.sleep(0))
        first = _switches(driver)
        assert _has_labels(first) == [True] * 4
        await_count = driver.async_update_advertisement.call_count
        driver.unpair(identifier)
        assert not driver.state.paired
        assert _has_labels(_switches(driver)) == [False] * 4
        assert driver.async_update_advertisement.call_count == await_count
        assert not group.labels_published
        _pair(driver)
        _switches(driver)
        driver.loop.run_until_complete(asyncio.sleep(0))
        assert _switches(driver) == first
    finally:
        driver.loop.run_until_complete(driver.async_stop())


OUTLETS = [
    {"entity_id": "switch.meross_ps_1_outlet_1", "name": "Outlet 1"},
    {"entity_id": "switch.meross_ps_1_outlet_2", "name": "Outlet 2"},
    {"entity_id": "switch.meross_ps_1_outlet_3", "name": "Outlet 3"},
    {"entity_id": "switch.meross_ps_1_outlet_4", "name": "Outlet 4"},
    {"entity_id": "switch.meross_ps_1_outlet_usb", "name": "USB"},
]
DND = {"entity_id": "light.meross_power_strip_1_dnd", "name": "DND"}


def _gang_ids(group, entity_id):
    on = group.on_chars[entity_id]
    service = on.service
    chars = {char.display_name: group.iid_manager.get_iid(char) for char in service.characteristics}
    configured = next(iid for svc, _char, iid, _label in group._configured_names if svc is service)
    return {
        "service": group.iid_manager.get_iid(service),
        "on": chars["On"],
        "name": chars["Name"],
        "configured_name": configured,
    }


def test_reordered_outlets_and_added_light_keep_existing_ids(setup_group):
    """A later edit must not reuse ids a paired phone has already seen."""
    build, _ = setup_group
    _driver, group = build(members=OUTLETS)
    group.set_labels_published(True)
    before = {member["entity_id"]: _gang_ids(group, member["entity_id"]) for member in OUTLETS}
    used = {iid for record in before.values() for iid in record.values()}

    edited = [OUTLETS[3], OUTLETS[0], OUTLETS[2], OUTLETS[1], DND]
    _driver2, edited_group = build(members=edited, service_ids=before)
    edited_group.set_labels_published(True)
    for member in edited[:-1]:
        assert _gang_ids(edited_group, member["entity_id"]) == before[member["entity_id"]]
    fresh = _gang_ids(edited_group, DND["entity_id"])
    assert len(set(fresh.values())) == 4
    assert used.isdisjoint(fresh.values())
    assert edited_group.service_ids() == {
        member["entity_id"]: _gang_ids(edited_group, member["entity_id"]) for member in edited
    }


def test_stop_cancels_pending_label_timer(setup_group):
    build, _ = setup_group
    driver, group = build()
    _start(driver)
    _pair(driver)
    _switches(driver)
    timer = driver._label_timer
    assert timer is not None
    driver.loop.run_until_complete(driver.async_stop())
    assert timer.cancelled()
    assert not group.labels_published


def test_membership_edit_keeps_pairing_and_bumps_config_version(setup_group):
    build, _ = setup_group
    old, group = build(members=OUTLETS)
    _pair(old)
    group.set_labels_published(True)
    old.state.set_accessories_hash(old.accessories_hash)
    saved = {member["entity_id"]: _gang_ids(group, member["entity_id"]) for member in OUTLETS}
    before = old.state.config_version
    old.persist()
    old.loop.run_until_complete(asyncio.sleep(0))

    edited = [OUTLETS[3], OUTLETS[0], OUTLETS[2], OUTLETS[1], DND]
    new, edited_group = build(members=edited, service_ids=saved)
    _start(new)
    try:
        assert new.state.mac == old.state.mac
        assert new.state.paired_clients == old.state.paired_clients
        assert new.state.config_version == before + 1
        for member in edited[:-1]:
            assert _gang_ids(edited_group, member["entity_id"]) == saved[member["entity_id"]]
    finally:
        new.loop.run_until_complete(new.async_stop())
