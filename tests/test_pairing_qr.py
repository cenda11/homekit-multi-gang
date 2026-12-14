"""The pairing image link works only until the bridge is paired or unloaded."""

import asyncio
import sys
import types
from collections import deque

from mg_under_test.pairing import pairing_qr_image

SECRET = "ab" * 16
QUERY = f"entry1-{SECRET}"
IMAGE = b"<svg>pair</svg>"


def test_qr_link_serves_the_image_for_the_current_secret():
    assert pairing_qr_image(QUERY, SECRET, IMAGE) == IMAGE


def test_qr_link_stops_when_the_secret_or_image_is_gone():
    """Pairing and unloading both clear the secret and the image."""
    assert pairing_qr_image(QUERY, None, None) is None
    assert pairing_qr_image(QUERY, None, IMAGE) is None
    assert pairing_qr_image(QUERY, SECRET, None) is None
    assert pairing_qr_image(QUERY, "other-secret", IMAGE) is None


def _runtime():
    """Import the bridge runtime behind stand-ins for Home Assistant."""
    if "homeassistant" not in sys.modules:
        ha = types.ModuleType("homeassistant")
        ha.__path__ = []
        aiohttp = types.ModuleType("aiohttp")
        aiohttp.web = types.ModuleType("aiohttp.web")
        aiohttp.web.Request = object
        aiohttp.web.Response = object
        sys.modules["aiohttp"] = aiohttp
        sys.modules["aiohttp.web"] = aiohttp.web
        modules = {
            "homeassistant": ha,
            "homeassistant.config_entries": types.ModuleType("homeassistant.config_entries"),
            "homeassistant.const": types.ModuleType("homeassistant.const"),
            "homeassistant.core": types.ModuleType("homeassistant.core"),
            "homeassistant.exceptions": types.ModuleType("homeassistant.exceptions"),
            "homeassistant.components": types.ModuleType("homeassistant.components"),
            "homeassistant.components.network": types.ModuleType("homeassistant.components.network"),
            "homeassistant.components.persistent_notification": types.ModuleType("homeassistant.components.persistent_notification"),
            "homeassistant.components.zeroconf": types.ModuleType("homeassistant.components.zeroconf"),
            "homeassistant.components.http": types.ModuleType("homeassistant.components.http"),
            "homeassistant.helpers": types.ModuleType("homeassistant.helpers"),
            "homeassistant.helpers.event": types.ModuleType("homeassistant.helpers.event"),
        }
        modules["homeassistant.const"].CONF_NAME = "name"
        modules["homeassistant.const"].CONF_PORT = "port"
        modules["homeassistant.const"].SERVICE_TURN_ON = "turn_on"
        modules["homeassistant.const"].SERVICE_TURN_OFF = "turn_off"
        modules["homeassistant.core"].HomeAssistant = object
        modules["homeassistant.core"].callback = lambda func: func
        modules["homeassistant.exceptions"].Unauthorized = type("Unauthorized", (Exception,), {})
        modules["homeassistant.components.http"].KEY_HASS = "hass"
        modules["homeassistant.components.http"].HomeAssistantView = object
        modules["homeassistant.components.persistent_notification"].async_dismiss = lambda *args, **kwargs: None
        modules["homeassistant.components.persistent_notification"].async_create = lambda *args, **kwargs: None
        modules["homeassistant.helpers.event"].async_track_state_change_event = lambda *args, **kwargs: None
        sys.modules.update(modules)
    from mg_under_test.runtime import MultiGangRuntime
    return MultiGangRuntime


def _stopped_runtime():
    runtime_type = _runtime()
    runtime = runtime_type.__new__(runtime_type)
    runtime._accepting = True
    runtime._started = False
    runtime._stop_lock = asyncio.Lock()
    runtime._unsub = None
    runtime._commands = deque()
    runtime._worker = None
    runtime.driver = None
    runtime.group = None
    runtime.hass = object()
    runtime.notification_id = "homekit_multi_gang_entry-1"
    runtime.pairing_qr = IMAGE
    runtime.pairing_qr_secret = SECRET
    return runtime


def test_unloading_the_bridge_drops_the_qr_secret():
    runtime = _stopped_runtime()
    asyncio.run(runtime.async_stop())
    assert runtime.pairing_qr is None
    assert runtime.pairing_qr_secret is None
    assert pairing_qr_image(QUERY, runtime.pairing_qr_secret, runtime.pairing_qr) is None


def test_pairing_drops_the_qr_secret():
    runtime = _stopped_runtime()
    runtime.driver = types.SimpleNamespace(state=types.SimpleNamespace(paired=True))
    runtime.async_pairing_notification()
    assert runtime.pairing_qr is None
    assert runtime.pairing_qr_secret is None
    assert pairing_qr_image(QUERY, runtime.pairing_qr_secret, runtime.pairing_qr) is None
