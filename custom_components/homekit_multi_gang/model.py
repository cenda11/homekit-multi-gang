"""Dependency-free validation and state helpers."""

from ipaddress import IPv4Address
import re

from .const import DEFAULT_PORT, MAX_GANGS, MIN_GANGS, SUPPORTED_DOMAINS


def validate_name(name: str) -> str:
    name = name.strip()
    if not 3 <= len(name) <= 25 or not re.search(r"[A-Za-z0-9]", name):
        raise ValueError("invalid_name")
    if any(ord(char) < 32 for char in name):
        raise ValueError("invalid_name")
    return name


def validate_entities(entities: list[str]) -> list[str]:
    if not MIN_GANGS <= len(entities) <= MAX_GANGS:
        raise ValueError("entity_count")
    if len(set(entities)) != len(entities):
        raise ValueError("duplicate_entities")
    for entity in entities:
        if not re.fullmatch(r"[a-z0-9_]+\.[a-z0-9_]+", entity):
            raise ValueError("invalid_entity")
        if entity.partition(".")[0] not in SUPPORTED_DOMAINS:
            raise ValueError("invalid_entity")
    return list(entities)


def next_available_port(used: set[int], probe, start: int = DEFAULT_PORT, span: int = 100) -> int | None:
    """First port at or after start that no bridge has saved and that probe accepts."""
    for port in range(start, min(start + span, 65536)):
        if port in used:
            continue
        if probe(port):
            return port
    return None


def validate_address(address: str) -> str:
    """Only a locally assigned unicast IPv4 address may be configured."""
    ip = IPv4Address(address.strip())
    if ip.is_loopback or ip.is_unspecified or ip.is_multicast or ip.is_reserved or ip.is_link_local:
        raise ValueError("invalid_address")
    return str(ip)


def members_from_names(entities: list[str], names: list[str]) -> list[dict[str, str]]:
    """Build gang members from Home Assistant friendly names."""
    validate_entities(entities)
    cleaned = [name.strip() for name in names]
    if len(cleaned) != len(entities) or any(
        not name or len(name.encode("utf-8")) > 64 or any(ord(c) < 32 for c in name)
        for name in cleaned
    ):
        raise ValueError("invalid_labels")
    if len({name.casefold() for name in cleaned}) != len(cleaned):
        raise ValueError("duplicate_labels")
    return [dict(entity_id=entity, name=name) for entity, name in zip(entities, cleaned, strict=True)]


def members_from_labels(entities: list[str], labels: str) -> list[dict[str, str]]:
    """Keep one label per line, in the same order as the selected entities."""
    return members_from_names(entities, [line.strip() for line in labels.splitlines()])


def merge_service_ids(previous: dict | None, current: dict) -> dict[str, dict[str, int]]:
    """Keep ids for gangs that were removed, and record ids for gangs that are present."""
    merged = {entity_id: dict(record) for entity_id, record in (previous or {}).items()}
    for entity_id, record in current.items():
        merged[entity_id] = dict(record)
    return merged


def state_to_bool(state: str | None) -> bool | None:
    """Do not treat missing, unknown or unavailable entities as off."""
    if state == "on":
        return True
    if state == "off":
        return False
    return None
