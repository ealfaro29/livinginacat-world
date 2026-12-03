import asyncio
import json
import threading
from unittest.mock import AsyncMock

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from entity.common import paths
from entity.core.server.app import build_server
from entity.entity import dispatcher
from entity.entity.tasks import Tasks


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "HOME", tmp_path)
    monkeypatch.setenv("ENTITY_ON_DEMAND", "1")
    monkeypatch.setattr(dispatcher, "can_run_tasks", lambda rig: True)
    return build_server()


async def tool(bundle, name, **args):
    result = await bundle.mcp.call_tool(name, args)
    assert not result.is_error
    return result.structured_content or json.loads(result.content[0].text)


@pytest.mark.asyncio
async def test_read_only_manual_close_survives_disconnect_and_excludes_other_tools(
    server, monkeypatch
):
    tasks = server.entity
    tid = (
        await tool(server, "entity_enqueue", title="Leer", request_id="manual-home")
    )["id"]
    await tool(server, "entity_start", task_id=tid)
    pending = tasks.submit("Siguiente", "queued-test")
    entered, release = threading.Event(), threading.Event()
    calls = []

    def home(*, observe_only=False):
        calls.append(observe_only)
        entered.set()
        assert release.wait(4)
        return {"status": "done", "moved": False}

    monkeypatch.setattr(server.controller, "entity_home_fast", home)
    closer = asyncio.create_task(
        tool(server, "entity_finish", task_id=tid, outcome="done")
    )
    try:
        assert await asyncio.to_thread(entered.wait, 2)
        retry = asyncio.create_task(
            tool(server, "entity_finish", task_id=tid, outcome="done")
        )
        assert tasks.claim_due() is None
        with pytest.raises(ToolError):
            await server.mcp.call_tool("home_screen", {})
        closer.cancel()
        with pytest.raises(asyncio.CancelledError):
            await closer
    finally:
        release.set()
    assert (await retry)["state"] == "done"
    assert (await tool(server, "entity_finish", task_id=tid, outcome="done"))[
        "state"
    ] == "done"
    assert calls == [False]
    assert tasks.claim_due()["id"] == pending


@pytest.mark.asyncio
async def test_manual_home_confirmation_is_read_only_after_prior_home(
    server, monkeypatch
):
    tid = server.entity.enqueue("Inicio", "tested-home")["id"]
    await server.entity.start(tid)
    calls = []

    def home(*, observe_only=False):
        calls.append(observe_only)
        return {"status": "done", "moved": not observe_only}

    monkeypatch.setattr(server.controller, "entity_home_fast", home)
    await tool(server, "entity_home_fast")
    assert server.entity.home_status(tid) == "confirmed"
    assert (await tool(server, "entity_finish", task_id=tid, outcome="done"))[
        "state"
    ] == "done"
    assert calls == [False, True]
    assert server.entity.home_status(tid) is None


@pytest.mark.asyncio
async def test_unstarted_stopped_wrong_lease_and_paused_do_not_return(tmp_path):
    tasks = Tasks(tmp_path / "tasks.sqlite3")
    home = AsyncMock()
    tid = tasks.enqueue("Primera", "a")["id"]
    other = tasks.enqueue("Segunda", "b")["id"]
    with pytest.raises(ToolError):
        await tasks.finish_manual(other, "done", home)
    await tasks.start(tid)
    tasks.control(tid, "pause")
    with pytest.raises(ToolError, match="paused"):
        await tasks.finish_manual(tid, "done", home)
    tasks.control(tid, "stop")
    assert (await tasks.finish_manual(tid, "done", home))["state"] == "cancelled"
    assert (await tasks.finish_manual(other, "cancelled", home))["state"] == "cancelled"
    web = tasks.submit("Online", "web-tasks")
    tasks.claim_due()
    with pytest.raises(ToolError, match="app owns"):
        await tasks.finish_manual(web, "done", home)
    home.assert_not_awaited()


@pytest.mark.asyncio
async def test_stop_during_manual_return_does_not_admit_another_gesture(tmp_path):
    tasks = Tasks(tmp_path / "jobs.sqlite3")
    tid = tasks.enqueue("Pulso", "pulse-return")["id"]
    await tasks.start(tid)
    entered, release = asyncio.Event(), asyncio.Event()
    landed = []

    @tasks.track
    async def tap():
        entered.set()
        await release.wait()
        landed.append(1)

    async def finish_at_home(outcome, summary):
        await tap()
        await tasks.checkpoint(tid)
        await tap()
        return outcome, summary

    closers = []
    close = asyncio.create_task(tasks.finish_manual(tid, "done", finish_at_home))
    await entered.wait()
    closers.append(
        asyncio.create_task(tasks.finish_manual(tid, "cancelled", finish_at_home))
    )
    await asyncio.sleep(0)
    assert tasks.control_state(tid) == "stopping"
    assert not close.done()
    release.set()
    for result in await asyncio.gather(close, *closers):
        assert result["state"] == "cancelled"
    assert landed == [1]


@pytest.mark.asyncio
async def test_a_read_preserves_home_but_a_new_gesture_invalidates_it(tmp_path):
    tasks = Tasks(tmp_path / "tasks.sqlite3")
    tid = tasks.enqueue("Home", "home-history")["id"]
    await tasks.start(tid)

    @tasks.track
    async def home_screen():
        return "ok"

    @tasks.track
    async def peek():
        return "view"

    @tasks.track
    async def tap(*, fail=False):
        if fail:
            raise OSError("serial")
        return "ok"

    await home_screen()
    await peek()
    assert tasks.home_status(tid) == "attempted"
    await tap()
    assert tasks.home_status(tid) is None
    with pytest.raises(OSError, match="serial"):
        await tap(fail=True)
    await peek()
    assert tasks.home_status(tid) == "unsafe"
    await tasks.finish(tid, "failed")
    assert tasks.home_status(tid) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("verified", [True, False])
async def test_manual_done_requires_read_only_picker_verification(
    server, monkeypatch, verified
):
    tid = server.entity.enqueue("Nuevo post", "manual-composer")["id"]
    await server.entity.start(tid)
    check = AsyncMock(return_value=verified)
    monkeypatch.setattr(dispatcher, "verify_instagram_composer", check)
    home = AsyncMock(return_value=("failed", "Sin confirmar"))
    monkeypatch.setattr(dispatcher, "complete_at_home", home)
    await server.mcp.call_tool("entity_finish", {"task_id": tid, "outcome": "done"})
    check.assert_awaited_once()
    last = server.entity.snapshot(operator=True)["last"]
    if verified:
        assert last["state"] == "done"
        assert "Nueva publicación" in last["result"]
        home.assert_not_awaited()
    else:
        assert last["state"] == "failed"
        home.assert_awaited_once()
