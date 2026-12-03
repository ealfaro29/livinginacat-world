"""Operator-only queue editing. Requests change the same durable rows the MKS reads."""

from starlette.responses import JSONResponse

from entity.core.bridge.handler import json_or_none
from entity.entity.readiness import task_readiness
from entity.entity.tasks import QueueError


def register(mcp, tasks, rig):
    @mcp.custom_route("/entity/api/phone/action", methods=["GET"])
    async def phone_action(request):
        return JSONResponse(
            {"action": tasks.phone_action()},
            headers={"Cache-Control": "private, no-store"},
        )

    @mcp.custom_route("/entity/api/tasks", methods=["GET", "POST"])
    async def task_queue(request):
        headers = {"Cache-Control": "private, no-store"}
        added = None
        try:
            if request.method == "POST":
                body = await json_or_none(request)
                if not isinstance(body, dict):
                    raise QueueError("invalid_task")
                action = body.get("action")
                if action == "add" and set(body) <= {
                    "action",
                    "instructions",
                    "request_id",
                    "run_at",
                    "publication",
                }:
                    added = tasks.submit(
                        body.get("instructions"),
                        body.get("request_id"),
                        body.get("run_at"),
                        publication=body.get("publication"),
                    )
                elif action == "move" and set(body) == {
                    "action",
                    "id",
                    "neighbor",
                    "direction",
                }:
                    tasks.move(body["id"], body["neighbor"], body["direction"])
                elif action == "remove" and set(body) == {"action", "id"}:
                    tasks.remove_waiting(body["id"])
                elif action in ("pause", "resume", "stop") and set(body) == {
                    "action",
                    "id",
                }:
                    tasks.control(body["id"], action)
                else:
                    raise QueueError("invalid_task")
            view = tasks.snapshot(operator=True)
            view["readiness"] = task_readiness(rig)
            view["ready"] = view["readiness"]["ready"]
            if added is not None:
                view["added"] = added
            return JSONResponse(view, headers=headers)
        except QueueError as exc:
            return JSONResponse(
                {"error": exc.code}, status_code=exc.status, headers=headers
            )
