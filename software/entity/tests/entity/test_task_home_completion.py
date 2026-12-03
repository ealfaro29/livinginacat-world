import asyncio
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest

from entity.entity import dispatcher
from entity.entity.tasks import Tasks


@pytest.fixture
def environment(tmp_path):
    tasks = Tasks(tmp_path / "tasks.sqlite3")
    rig = NS(ready=True, hardware_ready=True, calibration=NS(precision_verified=True))
    return tasks, rig


def home(status="done", *, moved=False, image=None):
    report = {"status": status, "moved": moved}
    if image:
        report["view_jpeg"] = image
    return NS(is_error=False, structured_content=report)


@pytest.mark.asyncio
@pytest.mark.parametrize("work_state", ["done", "failed"])
async def test_lease_keeps_work_result_and_next_task_waits_for_home(
    environment, work_state
):
    tasks, rig = environment
    current = tasks.submit("Revisar la pantalla", "home-first")
    following = tasks.submit("Siguiente pedido", "home-next")
    entered, release = asyncio.Event(), asyncio.Event()

    async def call_tool(name, args):
        assert name == "entity_home_fast" and args == {}
        entered.set()
        await release.wait()
        return home()

    work = AsyncMock(return_value=(work_state, "Resultado original"))
    running = asyncio.create_task(
        dispatcher.run_next(tasks, rig, NS(call_tool=call_tool), work)
    )
    await asyncio.wait_for(entered.wait(), 2)
    assert tasks.snapshot()["current"]["id"] == current and tasks.claim_due() is None
    release.set()
    assert await asyncio.wait_for(running, 2)
    last = tasks.snapshot(operator=True)["last"]
    assert (last["state"], last["result"]) == (work_state, "Resultado original")
    work.assert_awaited_once()
    assert tasks.claim_due()["id"] == following


@pytest.mark.asyncio
async def test_normal_failure_still_returns_to_home_once_then_observes(
    environment, observation_blocks, monkeypatch
):
    tasks, rig = environment
    tasks.submit("Abrir la pantalla", "failure-home")
    jpeg = observation_blocks()[0]["data"]
    phone = AsyncMock(
        side_effect=[home("unknown", image=jpeg), NS(is_error=False), home()]
    )
    monkeypatch.setattr(
        dispatcher, "_classify_closing_frame", AsyncMock(return_value="app")
    )
    await dispatcher.run_next(
        tasks,
        rig,
        NS(call_tool=phone),
        AsyncMock(return_value=("failed", "@unconfirmed")),
    )
    assert [(a.args[0], a.args[1]) for a in phone.await_args_list] == [
        ("entity_home_fast", {}),
        ("home_screen", {}),
        ("entity_home_fast", {"observe_only": True}),
    ]
    assert tasks.snapshot(operator=True)["last"]["result"] == "@unconfirmed"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("title", "moved", "first_args"),
    [
        ("Volvé a Inicio", False, {"observe_only": True}),
        ("Revisar la pantalla", True, {}),
    ],
)
async def test_uncertain_home_attempt_cannot_be_replayed(
    environment, observation_blocks, monkeypatch, title, moved, first_args
):
    tasks, rig = environment
    tasks.submit(title, "unconfirmed-home")
    phone = AsyncMock(
        return_value=home("unknown", moved=moved, image=observation_blocks()[0]["data"])
    )
    monkeypatch.setattr(
        dispatcher, "_classify_closing_frame", AsyncMock(return_value="app")
    )
    await dispatcher.run_next(
        tasks,
        rig,
        NS(call_tool=phone),
        AsyncMock(return_value=("failed", "Trabajo sin confirmar.")),
    )
    phone.assert_awaited_once_with("entity_home_fast", first_args)
    assert (
        tasks.snapshot(operator=True)["last"]["result"]
        == "@home_unconfirmed_failed\nTrabajo sin confirmar."
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["done", "failed"])
async def test_failed_home_preserves_full_result(environment, outcome):
    tasks, rig = environment
    tasks.submit("Trabajo", "full-home-result")
    summary = "x" * 2000
    phone = AsyncMock(side_effect=OSError("USB desconectado"))
    await dispatcher.run_next(
        tasks, rig, NS(call_tool=phone), AsyncMock(return_value=(outcome, summary))
    )
    last = tasks.snapshot(operator=True)["last"]
    assert (
        last["state"] == "failed"
        and last["result"] == f"@home_unconfirmed_{outcome}\n{summary}"
    )


@pytest.mark.asyncio
async def test_dropped_rig_does_not_start_a_closing_action(environment):
    tasks, rig = environment
    tasks.submit("Mover", "fault-home")

    async def work(*_):
        rig.ready = False
        return "failed", "@action_failed"

    phone = AsyncMock()
    await dispatcher.run_next(tasks, rig, NS(call_tool=phone), work)
    phone.assert_not_awaited()
    assert (
        tasks.snapshot(operator=True)["last"]["result"]
        == "@home_unconfirmed_failed\n@action_failed"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("end", ["resume", "stop", "interrupt"])
async def test_pause_stop_and_service_shutdown_during_closure(environment, end):
    tasks, rig = environment
    tid = tasks.submit("Tarea de prueba", "home-control")
    entered, exit_tool = asyncio.Event(), asyncio.Event()
    calls = []

    async def call_tool(name, _args):
        calls.append(name)
        entered.set()
        await exit_tool.wait()
        return home()

    runner = asyncio.create_task(
        dispatcher.run_next(
            tasks, rig, NS(call_tool=call_tool), AsyncMock(return_value=("done", "Ok"))
        )
    )
    await asyncio.wait_for(entered.wait(), 2)
    tasks.control(tid, "pause")
    if end == "stop":
        tasks.control(tid, "stop")
        assert await asyncio.wait_for(runner, 2)
        assert tasks.snapshot(operator=True)["last"]["result"] == "@operator_stopped"
    elif end == "interrupt":
        runner.cancel()
        with pytest.raises(asyncio.CancelledError):
            await runner
        assert tasks.snapshot()["last"]["state"] == "interrupted"
    else:
        exit_tool.set()
        await asyncio.sleep(0)
        assert not runner.done() and tasks.snapshot()["current"]["id"] == tid
        tasks.control(tid, "resume")
        assert await asyncio.wait_for(runner, 2)
        assert tasks.snapshot(operator=True)["last"]["result"] == "Ok"
    assert calls == ["entity_home_fast"]


@pytest.mark.asyncio
async def test_home_timeout_does_not_lose_successful_work(environment, monkeypatch):
    tasks, rig = environment
    tasks.submit("Esperar", "home-timeout")
    monkeypatch.setattr(dispatcher, "HOME_CLOSE_SECONDS", 0.01)

    async def never(*args):
        await asyncio.Event().wait()

    await asyncio.wait_for(
        dispatcher.run_next(
            tasks,
            rig,
            NS(call_tool=never),
            AsyncMock(return_value=("done", "Guardado")),
        ),
        2,
    )
    assert (
        tasks.snapshot(operator=True)["last"]["result"]
        == "@home_unconfirmed_done\nGuardado"
    )


@pytest.mark.asyncio
async def test_home_earlier_in_work_is_invalidated_when_another_app_opens(environment):
    tasks, rig = environment
    task_id = tasks.submit("Volver a Inicio y abrir la app", "earlier-home")

    @tasks.track
    async def entity_home_fast():
        return {"status": "done", "moved": True}

    @tasks.track
    async def tap():
        return []

    async def work(*_):
        await entity_home_fast()
        assert tasks.home_status(task_id) == "confirmed"
        await tap()
        assert tasks.home_status(task_id) is None
        return "done", "App abierta"

    phone = AsyncMock(return_value=home(moved=True))
    await dispatcher.run_next(tasks, rig, NS(call_tool=phone), work)
    phone.assert_awaited_once_with("entity_home_fast", {})
    assert tasks.snapshot(operator=True)["last"]["result"] == "App abierta"


@pytest.mark.asyncio
async def test_uncertain_physical_write_never_starts_another_action(environment):
    tasks, rig = environment
    tasks.submit("Usar la pantalla", "unsafe-home")

    async def failing(*_):
        raise OSError("USB disconnected before acknowledgement")

    phone = AsyncMock()
    await dispatcher.run_next(tasks, rig, NS(call_tool=phone), failing)
    phone.assert_not_awaited()
    assert (
        tasks.snapshot(operator=True)["last"]["result"]
        == "@home_unconfirmed_failed\n@execution_error"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "case",
    [
        "already_following",
        "work_failed",
        "other_profile",
        "stale",
        "dialog",
        "wrong_task",
        "passive",
        "lost_home",
        "still_in_app",
    ],
)
async def test_task_136_unclear_closure_requires_fresh_exact_profile_and_verifies_home(
    environment, observation_blocks, monkeypatch, case
):
    import time
    from unittest.mock import Mock

    from entity.entity import instagram_follow

    tasks, rig = environment
    text = (
        "Busca @tbnalfaro en instagram y siguelo"
        if case != "wrong_task"
        else "Abrir Fotos"
    )
    tid = tasks.submit(text, "task-136-closure")
    task = tasks.claim_due()
    assert task["id"] == tid
    jpeg = observation_blocks()[0]["data"]
    counters = []
    observed = NS()

    def evidence(report, username):
        assert username == "tbnalfaro" and report is observed
        if case == "other_profile":
            return None
        return NS(observed_after=time.time() - (30 if case == "stale" else 0))

    reader = Mock(side_effect=evidence)
    monkeypatch.setattr(
        instagram_follow, "verified_profile_observation", reader, raising=False
    )
    monkeypatch.setattr(
        dispatcher,
        "_classify_closing_frame",
        AsyncMock(return_value="dialog" if case == "dialog" else "unclear"),
    )

    async def tool(name, args):
        counters.append((name, args))
        if name == "entity_home_fast":
            if len(counters) == 1 or case == "still_in_app":
                return home("unknown", image=jpeg)
            return home()
        if name == "peek":
            return observed
        assert name == "home_screen"
        return NS(is_error=case == "lost_home")

    outcome = "failed" if case == "work_failed" else "done"
    with tasks.executing_web(tid):
        final, summary = await dispatcher.complete_at_home(
            tasks,
            tid,
            NS(call_tool=tool),
            rig,
            outcome,
            "Resultado del trabajo",
            home_status="attempted" if case == "passive" else None,
        )
    names = [name for name, _ in counters]
    if case in {"already_following", "work_failed"}:
        assert (final, summary) == (outcome, "Resultado del trabajo")
        assert names == ["entity_home_fast", "peek", "home_screen", "entity_home_fast"]
        assert counters[-1][1] == {"observe_only": True}
    else:
        assert final == "failed" and summary.startswith("@home_unconfirmed_")
        if case in {"wrong_task", "dialog", "passive"}:
            reader.assert_not_called()
            assert names == ["entity_home_fast"]
        elif case in {"stale", "other_profile"}:
            assert names == ["entity_home_fast", "peek"]
        else:
            assert names.count("home_screen") == 1
            assert names.count("peek") == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("follow", [False, True])
async def test_terminal_profile_closes_in_one_tracked_tool(environment, monkeypatch, follow):
    from contextlib import nullcontext
    from time import time
    from unittest.mock import Mock

    import cv2
    import numpy as np

    from entity.entity import home as home_module
    from entity.entity import instagram_follow

    tasks, _ = environment
    title = "Abre @tbnalfaro en Instagram" + (" y síguelo" if follow else "")
    tid = tasks.submit(title, "one-swipe")
    rig = Mock()
    rig.locked.return_value = nullcontext()
    rig.require_cam.return_value.wait_frames.return_value = True
    pattern = np.random.default_rng(7).integers(0, 256, (40, 20, 3), dtype=np.uint8)
    picture = cv2.resize(pattern, (90, 160), interpolation=cv2.INTER_NEAREST)
    reference = cv2.imencode(".jpg", picture)[1].tobytes()
    home_picture = np.full_like(picture, 180)
    memory = Mock()
    memory.matches.side_effect = lambda frame: np.array_equal(frame, home_picture)
    monkeypatch.setattr(home_module, "load_shortcut_memory", lambda: memory)
    mcp_result = NS()
    stamp = time() - 0.5

    async def open_profile(*_):
        entry = tasks.camera_feed.start_action(title, "peek", task_id=tid)
        tasks.camera_feed.set_image(entry, reference, captured_at=stamp)
        tasks.camera_feed.finish_action(entry)
        return mcp_result, "Perfil abierto"

    monkeypatch.setattr(dispatcher, "open_instagram_profile", open_profile)
    relationship = AsyncMock(return_value=(mcp_result, "Siguiendo"))
    monkeypatch.setattr(dispatcher, "follow_profile", relationship)

    def checked(result, username):
        assert result is mcp_result and username == "tbnalfaro"
        return NS(observed_after=stamp)

    monkeypatch.setattr(instagram_follow, "verified_profile_observation", checked)
    admitted = Mock()
    pictures = iter([picture, home_picture, home_picture])
    capture = Mock(side_effect=lambda: NS(frame=next(pictures), published_at=time()))

    @tasks.track
    async def entity_home_fast():
        return await asyncio.to_thread(
            home_module.return_home, rig, capture, Mock(side_effect=AssertionError),
            admitted_execute=admitted,
        )

    async def call_tool(name, args):
        assert (name, args) == ("entity_home_fast", {})
        return NS(is_error=False, structured_content=await entity_home_fast())

    phone = NS(list_tools=AsyncMock(return_value=[]), call_tool=AsyncMock(side_effect=call_tool))
    await dispatcher.run_next(tasks, rig, phone)
    last = tasks.snapshot(operator=True)["last"]
    assert last["state"] == "done"
    assert last["result"] == ("Siguiendo" if follow else "Perfil abierto")
    assert relationship.await_count == int(follow)
    phone.call_tool.assert_awaited_once()
    admitted.assert_called_once_with(home_module.HOME_SCREEN[0])
    rig.park.assert_called_once_with()
    assert memory.matches.call_count == 2
    rig.engaged.assert_not_called()
