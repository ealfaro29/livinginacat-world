"""LAN bridge — phone ↔ server state for text, screenshots, and calibration.

Three data flows:
1. Text → clipboard: Agent sends text → phone displays it → tap copies → confirms.
2. Screenshot upload: iOS Shortcut takes screenshot → POSTs to server.
3. Calibration: Server controls page display, page reports touch events.
"""

from entity.core.bridge.calib import CalibrationState
from entity.core.bridge.lan import bridge_base_urls, get_lan_ip, get_mdns_host
from entity.core.bridge.page import PageState
from entity.core.bridge.state import BridgeState

__all__ = [
    "bridge_base_urls",
    "get_lan_ip",
    "get_mdns_host",
    "BridgeState",
    "CalibrationState",
    "PageState",
]
