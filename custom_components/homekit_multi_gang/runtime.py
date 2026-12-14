"""Own an independent HAP listener and synchronise only explicitly selected entities."""

from __future__ import annotations

import asyncio
from collections import deque
from contextlib import suppress
import logging
from pathlib import Path
import secrets

from aiohttp import web
from homeassistant.components import network, persistent_notification, zeroconf
from homeassistant.components.http import KEY_HASS, HomeAssistantView
from homeassistant.exceptions import Unauthorized
from homeassistant.const import CONF_NAME, CONF_PORT, SERVICE_TURN_OFF, SERVICE_TURN_ON
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event
from pyhap.loader import get_loader

from .accessory import MultiGangAccessory, MultiGangDriver, PrivatePairingBridge
from .const import (
    CONF_ADDRESS, CONF_MEMBERS, CONF_SERVICE_IDS, DOMAIN, MAX_PENDING_COMMANDS, NAME, VERSION,
)
from .model import state_to_bool, validate_address
from .pairing import pairing_notification, pairing_qr_image, pairing_qr_svg

_LOGGER = logging.getLogger(__name__)


class PairingQRView(HomeAssistantView):
    """Serve one bridge's pairing QR. The secret in the URL is the credential."""

    url = f"/api/{DOMAIN}/pairingqr"
    name = f"api:{DOMAIN}:pairingqr"
    requires_auth = False

    async def get(self, request: web.Request) -> web.Response:
        """Return the SVG for a matching entry and secret."""
        if not request.query_string or "-" not in request.query_string:
            raise Unauthorized
        entry_id, _secret = request.query_string.split("-", 1)
        hass: HomeAssistant = request.app[KEY_HASS]
        entry = hass.config_entries.async_get_entry(entry_id)
        runtime = getattr(entry, "runtime_data", None) if entry and entry.domain == DOMAIN else None
        image = pairing_qr_image(
            request.query_string,
            getattr(runtime, "pairing_qr_secret", None),
            getattr(runtime, "pairing_qr", None),
        )
        if image is None:
            raise Unauthorized
        return web.Response(body=image, content_type="image/svg+xml")


def state_path(hass: HomeAssistant, entry_id: str) -> Path:
    return Path(hass.config.path(".storage", f"{DOMAIN}.{entry_id}.hap"))


class _SharedResponder:
    """Let HAP-python update and unregister this service without closing HA mDNS."""

    def __init__(self, responder):
        self._responder = responder

    def __getattr__(self, name):
        return getattr(self._responder, name)

    async def async_close(self):
        pass


class MultiGangRuntime:
    """Per-entry lifecycle. No cloud calls or edits to the native HomeKit bridge."""

    def __init__(self, hass, entry):
        self.hass = hass
        self.entry = entry
        self.driver = None
        self.group = None
        self._unsub = None
        self._commands: deque[tuple[str, bool]] = deque()
        self._worker: asyncio.Task | None = None
        self._accepting = False
        self._started = False
        self._stop_lock = asyncio.Lock()
        self.members = entry.data[CONF_MEMBERS]
        self.ids = {member["entity_id"] for member in self.members}
        self.notification_id = f"{DOMAIN}_{entry.entry_id}"
        self.pairing_qr: bytes | None = None
        self.pairing_qr_secret: str | None = None

    def _build(self, address: str, mdns):
        """Disk and loader operations are performed outside the HA event loop."""
        path = state_path(self.hass, self.entry.entry_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        name = self.entry.data[CONF_NAME]
        driver = MultiGangDriver(
            loop=self.hass.loop, address=address, port=self.entry.data[CONF_PORT],
            persist_file=str(path), loader=get_loader(), async_zeroconf_instance=_SharedResponder(mdns),
            zeroconf_server=f"mg-{self.entry.entry_id.lower()}-hap.local.",
        )
        # Use HA's shared responder; the driver only unregisters this entry's service.
        bridge = PrivatePairingBridge(driver, name)
        bridge.set_info_service(manufacturer="Home Assistant community", model=NAME,
                                serial_number=f"{self.entry.entry_id}-bridge", firmware_revision=VERSION)
        group = MultiGangAccessory(
            driver, name, self.entry.entry_id, self.members, self.async_queue_write,
            service_ids=self.entry.data.get(CONF_SERVICE_IDS),
        )
        bridge.add_accessory(group)
        driver.group = group
        driver.add_accessory(bridge)
        return driver, group

    async def async_start(self):
        configured_address = self.entry.data.get(CONF_ADDRESS, "")
        address = validate_address(configured_address or await network.async_get_source_ip(self.hass))
        mdns = await zeroconf.async_get_async_instance(self.hass)
        self.driver, self.group = await self.hass.async_add_executor_job(self._build, address, mdns)
        self.driver.pairing_changed = self.async_pairing_notification
        self._unsub = async_track_state_change_event(self.hass, self.ids, self.async_state_changed)
        for entity_id in self.ids:
            self.async_sync_entity(entity_id, notify=False)
        self._accepting = True
        try:
            await self.driver.async_start()
        except BaseException:
            # async_start can fail after creating the TCP listener but before mDNS completes.
            await self.async_stop()
            raise
        self._started = True
        self.async_pairing_notification()
        _LOGGER.info("Started %s on %s:%s", self.entry.title, address, self.entry.data[CONF_PORT])

    @callback
    def async_pairing_notification(self):
        if not self._accepting or self.driver is None or self.driver.state.paired:
            persistent_notification.async_dismiss(self.hass, self.notification_id)
            self.pairing_qr = None
            self.pairing_qr_secret = None
            return
        pin = self.driver.state.pincode.decode("ascii")
        secret = secrets.token_hex(32)
        try:
            self.pairing_qr = pairing_qr_svg(self.driver.accessory.xhm_uri())
            self.pairing_qr_secret = secret
            message = pairing_notification(self.entry.title, pin, self.entry.entry_id, secret)
        except Exception:
            _LOGGER.exception("Could not build the pairing QR for %s", self.entry.title)
            self.pairing_qr = None
            self.pairing_qr_secret = None
            message = (
                f"To set up {self.entry.title} in the Home app, "
                f"enter the following code:\n### {pin}"
            )
        persistent_notification.async_create(
            self.hass,
            message,
            title=f"{NAME} Pairing",
            notification_id=self.notification_id,
        )

    @callback
    def async_sync_entity(self, entity_id, *, notify=True):
        state = self.hass.states.get(entity_id)
        self.group.sync(entity_id, state_to_bool(state.state if state else None), notify=notify)

    @callback
    def async_state_changed(self, event):
        if self._accepting:
            self.async_sync_entity(event.data["entity_id"])

    @callback
    def async_queue_write(self, entity_id: str, value: bool):
        """HAP callback runs on HA's event loop; do not block on physical I/O."""
        if not self._accepting or entity_id not in self.ids:
            raise RuntimeError("Group is stopping or entity is not configured")
        state = self.hass.states.get(entity_id)
        if state_to_bool(state.state if state else None) is None:
            raise RuntimeError("Entity unavailable")
        if len(self._commands) >= MAX_PENDING_COMMANDS:
            raise RuntimeError("Command queue full")
        self._commands.append((entity_id, value))
        if self._worker is None or self._worker.done():
            self._worker = self.entry.async_create_task(self.hass, self._async_process(), f"{DOMAIN} writes")

    async def _async_process(self):
        """Serialize requests across gangs (important for shared zone controllers)."""
        while self._accepting and self._commands:
            entity_id, value = self._commands.popleft()
            try:
                state = self.hass.states.get(entity_id)
                if state_to_bool(state.state if state else None) is None:
                    raise RuntimeError("Entity no longer available")
                await self.hass.services.async_call(
                    entity_id.partition(".")[0], SERVICE_TURN_ON if value else SERVICE_TURN_OFF,
                    {"entity_id": entity_id}, blocking=True,
                )
            except asyncio.CancelledError:
                raise
            except Exception:
                _LOGGER.exception("HomeKit command failed for %s", entity_id)
            finally:
                # HA remains authoritative; any later state event will also update HomeKit.
                self.async_sync_entity(entity_id)

    async def async_stop(self):
        """Idempotent cleanup for unload, shutdown and failed starts."""
        async with self._stop_lock:
            self._accepting = False
            if self._unsub:
                self._unsub()
                self._unsub = None
            self._commands.clear()
            if self._worker and not self._worker.done():
                self._worker.cancel()
                with suppress(asyncio.CancelledError):
                    await self._worker
            self._worker = None
            persistent_notification.async_dismiss(self.hass, self.notification_id)
            self.pairing_qr = None
            self.pairing_qr_secret = None
            driver = self.driver
            if driver is None:
                return
            driver.pairing_changed = None
            driver.cancel_label_publication()
            try:
                if self._started:
                    await driver.async_stop()
                    if driver.http_server.server is not None:
                        await asyncio.wait_for(driver.http_server.server.wait_closed(), timeout=3)
                else:
                    await self._async_partial_stop(driver)
            except Exception:
                _LOGGER.exception("HomeKit shutdown failed; attempting listener cleanup")
                await self._async_partial_stop(driver)
            finally:
                self._started = False
                self.driver = None
                self.group = None

    @staticmethod
    async def _async_partial_stop(driver):
        """Close only resources owned by this driver after a partial startup."""
        driver.stop_event.set()
        if driver.aio_stop_event is not None:
            driver.aio_stop_event.set()
        server = driver.http_server.server
        if server is not None:
            driver.http_server.async_stop()
            with suppress(TimeoutError):
                await asyncio.wait_for(server.wait_closed(), timeout=3)
        if driver.advertiser is not None:
            try:
                if driver.mdns_service_info is not None:
                    await driver.advertiser.async_unregister_service(driver.mdns_service_info)
            except Exception:
                _LOGGER.debug("mDNS unregister during cleanup failed", exc_info=True)
