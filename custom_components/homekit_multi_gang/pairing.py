"""Pairing QR image, in the same SVG form as Home Assistant's HomeKit Bridge."""

from __future__ import annotations

from hmac import compare_digest
import io

import pyqrcode

from .const import DOMAIN


def pairing_qr_svg(uri: str) -> bytes:
    """Render an X-HM setup URI as the SVG Home Assistant shows in notifications."""
    buffer = io.BytesIO()
    pyqrcode.create(uri).svg(buffer, scale=5, module_color="#000", background="#FFF")
    return buffer.getvalue()


def pairing_qr_image(query_string: str, secret: str | None, image: bytes | None) -> bytes | None:
    """Return the SVG only while this bridge is still offering that secret.

    Pairing and unloading both drop the secret and the image, so an old link stops working.
    """
    if not query_string or "-" not in query_string:
        return None
    _entry_id, requested = query_string.split("-", 1)
    if not requested or not isinstance(secret, str) or not image or not compare_digest(requested, secret):
        return None
    return image


def pairing_notification(bridge_name: str, pin: str, entry_id: str, secret: str) -> str:
    """Notification body with the setup code and a scannable image."""
    return (
        f"To set up {bridge_name} in the Home app, "
        "scan the QR code or enter the following code:\n"
        f"### {pin}\n"
        f"![image](/api/{DOMAIN}/pairingqr?{entry_id}-{secret})"
    )
