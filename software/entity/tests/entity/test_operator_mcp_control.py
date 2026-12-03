import json
import runpy
from pathlib import Path
from unittest.mock import Mock

import pytest
from mcp.server.mcpserver.exceptions import ToolError


@pytest.fixture
def adapter(monkeypatch):
    module = runpy.run_path(
        str(Path(__file__).parents[2] / "remote" / "mcp" / "alfonsito.py")
    )
    portal = module["portal"]
    portal.token = "simulated"
    request = Mock(return_value=(200, {}, b'{"queue": [], "current": null}'))
    monkeypatch.setattr(portal, "request", request)
    return module["server"], request


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "action,wire", [("pausar", "pause"), ("reanudar", "resume"), ("detener", "stop")]
)
async def test_operator_mcp_sends_only_the_requested_task_id(adapter, action, wire):
    server, request = adapter
    tools = {tool.name: tool for tool in await server.list_tools()}
    schema = tools["alfonsito_controlar_tarea"].input_schema
    assert set(schema["required"]) == {"id", "accion"}

    await server.call_tool("alfonsito_controlar_tarea", {"id": 72, "accion": action})
    assert request.call_count == 1
    method, path, body, content_type = request.call_args.args
    assert (method, path, content_type) == (
        "POST",
        "/entity/api/tasks",
        "application/json",
    )
    assert json.loads(body) == {"id": 72, "action": wire}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad",
    [
        {"accion": "detener"},
        {"id": True, "accion": "detener"},
        {"id": -1, "accion": "pausar"},
        {"id": 72, "accion": "next"},
    ],
)
async def test_operator_mcp_invalid_control_cannot_send_an_http_request(adapter, bad):
    server, request = adapter
    with pytest.raises(ToolError):
        await server.call_tool("alfonsito_controlar_tarea", bad)
    request.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("attach", [False, True])
async def test_mcp_upload_id_is_optional_and_bound_to_the_requested_post(
    adapter, attach
):
    server, request = adapter
    params = {
        "instruccion": "Post this image on Instagram",
        "solicitud_id": "ig-task-one",
    }
    if attach:
        params["medio_id"] = "ig-image-one"
    await server.call_tool("alfonsito_enviar", params)
    method, path, body, _ = request.call_args.args
    assert (method, path) == ("POST", "/entity/api/tasks")
    expected = {
        "action": "add",
        "instructions": params["instruccion"],
        "request_id": "ig-task-one",
        "run_at": None,
    }
    if attach:
        expected["media_id"] = "ig-image-one"
    assert json.loads(body) == expected
