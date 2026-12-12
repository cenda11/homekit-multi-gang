"""Pairing QR image, in the same SVG form as Home Assistant's HomeKit Bridge."""

from __future__ import annotations

import io

import pyqrcode

from .const import DOMAIN


def pairing_qr_svg(uri: str) -> bytes:
    """Render an X-HM setup URI as the SVG Home Assistant shows in notifications."""
    buffer = io.BytesIO()
    pyqrcode.create(uri).svg(buffer, scale=5, module_color="#000", background="#FFF")
    return buffer.getvalue()


def pairing_notification(bridge_name: str, pin: str, entry_id: str, secret: str) -> str:
    """Notification body with the setup code and a scannable image."""
    return (
        f"To set up {bridge_name} in the Home app, "
        "scan the QR code or enter the following code:\n"
        f"### {pin}\n"
        f"![image](/api/{DOMAIN}/pairingqr?{entry_id}-{secret})"
    )
