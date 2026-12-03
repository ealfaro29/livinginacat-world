"""Operator-only MCP lifecycle and read-only touchscreen routes."""

import asyncio
from functools import partial
from pathlib import Path
from typing import Literal

from mcp.server.mcpserver.exceptions import ToolError
from starlette.responses import FileResponse, JSONResponse

from entity.core.server.types import ClipboardText
from entity.entity import camera, camera_feed, dispatcher, task_routes, travel
from entity.entity.pulse_hardware import run_on_rig
from entity.entity.readiness import task_readiness
from entity.entity.reference_control import register_reference
from entity.entity.tasks import Tasks

ASSETS = Path(__file__).resolve().parents[1] / "static" / "entity"


def register(mcp, tasks: Tasks, rig, display=None):
    register_reference(mcp, rig)
    travel.register(mcp, rig, tasks)
    camera.register(mcp, rig, tasks)
    camera_feed.register(mcp, tasks.camera_feed)
    task_routes.register(mcp, tasks, rig)

    @mcp.custom_route("/entity/travel", methods=["GET"])
    async def travel_page(request):
        return FileResponse(
            ASSETS / "travel.html", headers={"Cache-Control": "no-store"}
        )

    async def published(result):
        if display is not None:
            await asyncio.to_thread(display.sync)
        return result

    def state():
        hardware = rig.status()
        return tasks.snapshot() | {
            "readiness": task_readiness(rig),
            "hardware": {
                key: bool(hardware.get(key))
                for key in ("arm", "camera", "bridge", "ready")
            },
        }

    @mcp.tool()
    async def entity_enqueue(title: str, request_id: str) -> dict:
        """Queue one explicit operator request without moving. Reuse request_id to retry."""
        return await published(tasks.enqueue(title, request_id))

    @mcp.tool()
    async def entity_start(task_id: int) -> dict:
        """Mark the first queued request current before sending its MCP actions."""
        return await published(await tasks.start(task_id))

    @mcp.tool()
    async def entity_finish(
        task_id: int, outcome: Literal["done", "failed", "cancelled"]
    ) -> dict:
        """Verify the requested New post picker or return to Home. Cancelling skips navigation."""
        complete = partial(dispatcher.complete_manual_task, tasks, task_id, mcp, rig)
        return await published(await tasks.finish_manual(task_id, outcome, complete))

    @mcp.tool()
    @tasks.track
    async def entity_play_pulse(task_id: int, round_id: str, port: int = 8050) -> dict:
        """Play an operator-started Pulse round using the camera and real touchscreen acknowledgements."""
        if not tasks.is_running_request(task_id, "pulse-" + round_id):
            return {"reason": "lost"}
        return await asyncio.to_thread(run_on_rig, rig, round_id, port)

    @mcp.tool()
    async def entity_prepare_shortcut_clipboard(text: ClipboardText) -> dict:
        """Prepare this task's exact term for the Home Screen Clipboard shortcut."""
        if tasks.lock.locked():
            raise ToolError("Wait for the current action before preparing the clipboard.")
        task_id = tasks.shortcut_task_id()
        read = partial(tasks.shortcut_clipboard_term, task_id)
        if read() != text:
            raise ToolError("The clipboard value must match the current task's term.")
        return {"ticket": rig.require_bridge().prepare_shortcut_text(task_id, read)}

    @mcp.tool()
    async def entity_shortcut_clipboard_receipt(ticket: str) -> dict:
        """Check if the installed shortcut fetched its term; returns immediately."""
        task_id = tasks.shortcut_task_id()
        return {"status": rig.require_bridge().shortcut_text_receipt(task_id, ticket)}

    @mcp.tool()
    async def entity_status() -> dict:
        """Read the current task, live action, waiting tasks and rig connection state."""
        return state()

    @mcp.custom_route("/entity/state", methods=["GET"])
    async def panel_state(request):
        return JSONResponse(state(), headers={"Cache-Control": "no-store"})

    @mcp.custom_route("/entity/display/state", methods=["GET"])
    async def display_state(request):
        return JSONResponse(
            display.report if display else {"connected": False},
            headers={"Cache-Control": "no-store"},
        )

    @mcp.custom_route("/entity/", methods=["GET"])
    async def panel(request):
        return FileResponse(
            ASSETS / "index.html", headers={"Cache-Control": "no-cache"}
        )

    @mcp.custom_route("/entity/sentient.svg", methods=["GET"])
    async def symbol(request):
        return FileResponse(ASSETS / "sentient.svg", media_type="image/svg+xml")

    @mcp.custom_route("/entity/space-grotesk.ttf", methods=["GET"])
    async def font(request):
        return FileResponse(ASSETS / "space-grotesk.ttf", media_type="font/ttf")
