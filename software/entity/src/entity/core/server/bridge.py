"""Bridge HTTP routes over bridge handlers and setup-owned pages.

The MCP tools that talk to the bridge live in server/tools.py — every
tool in the project is registered there. This module only wires up HTTP
routes, split across the two planes (see core/server/planes.py):

- ``register`` — control-plane routes (loopback): the QR page, mode
  switching, and the recent-uploads fetch. Callers are the desktop
  browser and local tools, never the phone.
- ``register_phone`` — the LAN-facing routes the phone actually touches:
  the bridge page, its poll/touch/dimension XHRs, and the two iOS
  Shortcut endpoints (screenshot upload, clipboard fetch).
"""

import asyncio
import json
import logging
import re
from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.responses import Response
from starlette.websockets import WebSocket, WebSocketDisconnect

from entity.core.bridge import BridgeState, CalibrationState, PageState
from entity.core.bridge.handler import (
    handle_calib_touch,
    handle_clipboard_copied,
    handle_clipboard_fetch,
    handle_mode_switch,
    handle_phone_state,
    handle_recent_screenshots,
    handle_screen_dimension,
    handle_screenshot_upload,
)
from entity.core.server.planes import PhoneApp
from entity.core.setup.pages import serve_bridge_page, serve_qr_page

if TYPE_CHECKING:
    from mcp.server.mcpserver import MCPServer

log = logging.getLogger(__name__)


def register(
    mcp: "MCPServer",
    bridge: BridgeState,
    phone: PageState,
) -> None:
    """Register the control-plane bridge routes (loopback callers only).
    (No ``calib`` here — only the phone-facing routes touch it.)"""

    @mcp.custom_route("/api/bridge/qr", methods=["GET"])
    async def _qr(request: Request) -> Response:
        return await serve_qr_page(request)

    @mcp.custom_route("/api/bridge/recent-screenshots", methods=["GET"])
    async def _bridge_recent_screenshots(request: Request) -> Response:
        return await handle_recent_screenshots(request, bridge)

    @mcp.custom_route("/api/bridge/switch", methods=["POST"])
    async def _bridge_switch(request: Request) -> Response:
        return await handle_mode_switch(request, phone)


def register_phone(
    app: PhoneApp,
    bridge: BridgeState,
    calib: CalibrationState,
    phone: PageState,
) -> None:
    """Register the phone-facing routes on the LAN bridge app.

    ``app`` exposes the same ``custom_route`` decorator shape as MCPServer
    (see ``planes.PhoneApp``) so both planes register identically.
    """

    async def _phone_socket(socket: WebSocket) -> None:
        # Only the fixed loopback relay may open this remote transport.
        # Local Safari and the Shortcut endpoints retain the LAN HTTP route.
        lease = socket.headers.get("x-entity-bridge-lease", "")
        if (
            not re.fullmatch(r"[1-9][0-9]?", lease)
            or not 1 <= int(lease) <= 60
            or not socket.client
            or socket.client.host != "127.0.0.1"
            or socket.headers.get("origin") != f"http://{socket.headers.get('host')}"
        ):
            await socket.close(code=1008)
            return
        await socket.accept()
        viewer = ""
        try:
            async with asyncio.timeout(int(lease)):
                initial = json.loads(await asyncio.wait_for(socket.receive_text(), 2))
                candidate = initial.get("viewer") if isinstance(initial, dict) else None
                if not isinstance(candidate, str) or not re.fullmatch(
                    r"(?:[0-9a-f]{24})?", candidate
                ):
                    await socket.close(code=1008)
                    return
                viewer = candidate
                while True:
                    phone.bridge.poll()
                    phone.bridge.note_phone_ip(socket.client.host)
                    await socket.send_json(phone.poll_view(viewer, "", ""))
                    # One in-flight frame, so slow viewers do not accumulate a
                    # backlog. The unchanged challenge logic dates the frame
                    # at issuance and consumes it once for this mode and phase.
                    shown = await asyncio.wait_for(socket.receive_text(), 2)
                    if not re.fullmatch(r"(?:[0-9a-f]{24})?", shown):
                        await socket.close(code=1008)
                        return
                    phone.acknowledge_view(viewer, shown)
                    try:
                        # Wait for transport disconnect even between frames.
                        await asyncio.wait_for(socket.receive_text(), 0.25)
                    except TimeoutError:
                        continue
                    await socket.close(code=1008)
                    return
        except TimeoutError:
            if viewer:
                phone.poll_view("", "", viewer)
                viewer = ""
            await socket.close(code=1001)
        except (WebSocketDisconnect, OSError):
            pass
        except (ValueError, KeyError, RecursionError):
            await socket.close(code=1008)
        finally:
            if viewer:
                phone.poll_view("", "", viewer)

    app.register_remote_socket(_phone_socket)

    @app.custom_route("/bridge", methods=["GET"])
    async def _phone_page(request: Request) -> Response:
        return await serve_bridge_page(request)

    @app.custom_route("/api/bridge/state", methods=["GET"])
    async def _phone_state(request: Request) -> Response:
        return await handle_phone_state(request, phone)

    @app.custom_route("/api/bridge/tapped", methods=["POST"])
    async def _bridge_tapped(request: Request) -> Response:
        return await handle_clipboard_copied(request, bridge)

    @app.custom_route("/api/bridge/screen-dimension", methods=["POST"])
    async def _bridge_screen_dimension(request: Request) -> Response:
        return await handle_screen_dimension(request, calib)

    @app.custom_route("/api/bridge/screenshot", methods=["POST"])
    async def _bridge_screenshot(request: Request) -> Response:
        return await handle_screenshot_upload(request, bridge)

    @app.custom_route("/api/bridge/clipboard", methods=["GET"])
    async def _bridge_clipboard(request: Request) -> Response:
        return await handle_clipboard_fetch(request, bridge)

    @app.custom_route("/api/bridge/touch", methods=["POST"])
    async def _calib_touch(request: Request) -> Response:
        return await handle_calib_touch(request, calib, phone)
