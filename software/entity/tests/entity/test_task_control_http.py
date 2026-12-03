from types import SimpleNamespace
from unittest.mock import AsyncMock

from starlette.testclient import TestClient

from entity.common import paths
from entity.core.server.app import build_server
from entity.core.server.planes import build_control_app
from entity.entity import dispatcher


async def test_website_follow_uses_the_task_handle_and_profilegram(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(paths, "HOME", tmp_path)
    monkeypatch.setenv("ENTITY_ON_DEMAND", "1")
    server = build_server()
    origin = "http://127.0.0.1"
    text = "go to @artificialntellligence and follow the page"
    with TestClient(build_control_app(server.mcp), base_url=origin) as client:
        submitted = client.post(
            "/entity/api/tasks",
            headers={"Origin": origin},
            json={
                "action": "add",
                "request_id": "web-profile-demo",
                "instructions": text,
            },
        )
        submitted.raise_for_status()
    task = server.entity.claim_due()
    assert task["id"] == submitted.json()["added"]
    assert task["instructions"] == task["title"] == text
    username = server.entity.shortcut_clipboard_term(task["id"])
    assert username == "artificialntellligence"

    screen = object()
    open_profile = AsyncMock(return_value=(screen, "ProfileGram"))
    follow = AsyncMock(return_value=(screen, "Following"))
    monkeypatch.setattr(dispatcher, "open_instagram_profile", open_profile)
    monkeypatch.setattr(dispatcher, "follow_profile", follow)
    mcp = SimpleNamespace(list_tools=AsyncMock(return_value=[]))
    outcome = await dispatcher.run_request(task["instructions"], mcp)
    request = open_profile.await_args.args[0]
    assert request.username == username
    assert follow.await_args.args[:2] == (screen, request)
    assert outcome == ("done", "Following")


def test_operator_controls_only_the_task_named_in_the_request(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "HOME", tmp_path)
    monkeypatch.setenv("ENTITY_ON_DEMAND", "1")
    server = build_server()
    tasks = server.entity
    active = tasks.submit("Primera tarea", "control-http-first")
    waiting = tasks.submit("Segunda tarea", "control-http-next")
    assert tasks.claim_due()["id"] == active
    route = "/entity/api/tasks"
    origin = "http://127.0.0.1"
    with TestClient(build_control_app(server.mcp), base_url=origin) as client:

        def control(action, id):
            return client.post(
                route, headers={"Origin": origin}, json={"action": action, "id": id}
            )

        assert (
            client.post(
                route, headers={"Origin": origin}, json={"action": "stop"}
            ).status_code
            == 400
        )
        assert control("stop", True).status_code == 400
        assert control("pause", waiting).status_code == 409
        assert control("pause", active).json()["current"]["control"] == "paused"
        assert control("pause", active).json()["current"]["control"] == "paused"
        assert client.get("/entity/state").json()["current"]["control"] == "paused"
        assert control("resume", active).json()["current"]["control"] == "running"
        assert control("stop", active).is_success
        view = client.get(route).json()
        assert (
            view["last"]["id"] == active
            and view["last"]["result"] == "@operator_stopped"
        )
        assert view["current"] is None and [row["id"] for row in view["queue"]] == [
            waiting
        ]
        assert tasks.claim_due()["id"] == waiting
        assert control("stop", active).is_success
        assert control("resume", active).status_code == 409
        assert client.get(route).json()["current"]["id"] == waiting
    with TestClient(server.phone_app.build()) as phone:
        assert (
            phone.post(route, json={"action": "stop", "id": waiting}).status_code == 404
        )
