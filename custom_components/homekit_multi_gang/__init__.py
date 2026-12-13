"""HomeKit Multi-Gang custom integration."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv

from .const import CONF_SERVICE_IDS
from .model import merge_service_ids
from .runtime import MultiGangRuntime, PairingQRView, state_path

_LOGGER = logging.getLogger(__name__)
CONFIG_SCHEMA = cv.config_entry_only_config_schema("homekit_multi_gang")
# Entry ids whose next update only records service ids and must not reload the bridge.
_persisting_ids: set[str] = set()


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Register the pairing QR image. Config entries start their own bridges."""
    hass.http.register_view(PairingQRView)
    return True


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload after a membership edit. Ignore the write that only stores service ids."""
    if entry.entry_id in _persisting_ids:
        _persisting_ids.discard(entry.entry_id)
        return
    await hass.config_entries.async_reload(entry.entry_id)


def _store_service_ids(hass: HomeAssistant, entry: ConfigEntry, runtime: MultiGangRuntime) -> None:
    current = entry.data.get(CONF_SERVICE_IDS)
    merged = merge_service_ids(current, runtime.group.service_ids())
    if merged == current:
        return
    data = {**entry.data, CONF_SERVICE_IDS: merged}
    _persisting_ids.add(entry.entry_id)
    if not hass.config_entries.async_update_entry(entry, data=data):
        _persisting_ids.discard(entry.entry_id)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Start a bridge without modifying or depending on a native bridge config entry."""
    runtime = MultiGangRuntime(hass, entry)
    try:
        await runtime.async_start()
    except Exception as err:
        await runtime.async_stop()
        _LOGGER.warning("Multi-Gang startup failed for %s (%s)", entry.title, type(err).__name__, exc_info=True)
        raise ConfigEntryNotReady(f"Could not start HomeKit Multi-Gang ({type(err).__name__}); check logs") from err
    entry.runtime_data = runtime
    entry.async_on_unload(entry.add_update_listener(async_reload_entry))
    _store_service_ids(hass, entry, runtime)

    async def shutdown(_event):
        await runtime.async_stop()

    entry.async_on_unload(hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, shutdown))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Stop listener and subscriptions without deleting pairing identity."""
    await entry.runtime_data.async_stop()
    return True


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Removing the entry intentionally destroys this entry's pairing identity."""
    await hass.async_add_executor_job(lambda: state_path(hass, entry.entry_id).unlink(missing_ok=True))
