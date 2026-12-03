"""Setup completion: return home, settle the camera, then confirm readiness."""

import asyncio
import logging
import re
from collections import deque
from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.responses import JSONResponse

from entity.core.bridge.handler import json_or_none
from entity.core.setup.run_log import run_setup_step

if TYPE_CHECKING:
    from mcp.server.mcpserver import MCPServer

    from entity.core.orchestration import Entity

log = logging.getLogger(__name__)
HOME_SETTLE_SECONDS = 3.0


def register(mcp: "MCPServer", controller: "Entity") -> None:
    """Register completion endpoints; the server owns accepted wizard requests."""
    work: asyncio.Task[tuple[dict, int]] | None = None
    home_receipts: deque[str] = deque(maxlen=64)

    def remember_home(request_id: str) -> None:
        if request_id not in home_receipts:
            home_receipts.append(request_id)

    def mark_ready() -> dict:
        return {"ready": controller.become_ready()}

    def missing_prerequisite() -> str | None:
        rig = controller.rig
        if not rig.hardware_ready:
            return "hardware_not_ready"
        if not rig.origin_pinned:
            return "reference_unconfirmed"
        if not rig.calibration.precision_verified:
            return "precision_unverified"
        return None

    def finish_ready() -> dict:
        if missing_prerequisite():
            return {"ready": False}
        settled = controller.become_ready()
        return {
            "ready": bool(
                settled and controller.rig.ready and not missing_prerequisite()
            )
        }

    async def finish(request_id: str) -> tuple[dict, int]:
        missing = missing_prerequisite()
        if missing:
            return {
                "finish_setup": True,
                "phase": "prerequisites",
                "error": missing,
            }, 409
        if controller.rig.ready is True:
            return {"ok": True, "finish_setup": True}, 200

        phase = "home"
        try:
            if request_id not in home_receipts:
                await asyncio.to_thread(
                    run_setup_step,
                    controller.rig,
                    "finish.home",
                    controller.home_screen,
                )
                remember_home(request_id)
                # Preserve the scene-settling interval used by both setup clients.
                await asyncio.sleep(HOME_SETTLE_SECONDS)
            phase = "ready"
            result = await asyncio.to_thread(
                run_setup_step, controller.rig, "finish.ready", finish_ready
            )
            if result["ready"]:
                return {"ok": True, "finish_setup": True}, 200
            return {"finish_setup": True, "phase": phase, "error": "not_ready"}, 503
        except Exception as exc:
            log.exception("Wizard completion failed during %s", phase)
            return {"finish_setup": True, "phase": phase, "error": str(exc)}, 503

    @mcp.custom_route("/api/phone/home", methods=["POST"])
    async def _home(request: Request) -> JSONResponse:
        nonlocal work
        body = await json_or_none(request, allow_empty=True)
        if body == {}:
            # Legacy UI and CLI use Home and Ready as two separate operations.
            try:
                await asyncio.to_thread(
                    run_setup_step,
                    controller.rig,
                    "finish.home",
                    controller.home_screen,
                )
                return JSONResponse({"ok": True})
            except Exception as exc:
                log.exception("home_screen failed")
                return JSONResponse({"error": str(exc)}, status_code=503)
        if (
            body is None
            or set(body) != {"finish_setup", "request_id"}
            or body["finish_setup"] is not True
            or not isinstance(body["request_id"], str)
            or not re.fullmatch(r"[a-f0-9]{32}", body["request_id"])
        ):
            return JSONResponse({"error": "invalid_finish_request"}, status_code=400)

        # Routing runs on one event loop. Publish the task before the first await,
        # so concurrent submissions share the operation even if a waiter leaves.
        request_id = body["request_id"]
        if work is None or work.done():
            work = asyncio.create_task(finish(request_id))
        else:
            # A second tab can join an in-flight setup under its own request ID.
            # Preserve its Home receipt even if that HTTP request is cancelled.
            def joined(done: asyncio.Task[tuple[dict, int]]) -> None:
                if not done.cancelled():
                    reply, _ = done.result()
                    if reply.get("ok") or reply.get("phase") == "ready":
                        remember_home(request_id)

            work.add_done_callback(joined)
        data, status = await asyncio.shield(work)
        return JSONResponse(data, status_code=status)

    @mcp.custom_route("/api/ready", methods=["POST"])
    async def _mark_ready(request: Request) -> JSONResponse:
        # Preserve the asynchronous CLI / legacy portal contract.
        asyncio.get_running_loop().run_in_executor(
            None, run_setup_step, controller.rig, "finish.ready", mark_ready
        )
        return JSONResponse({"ok": True})
