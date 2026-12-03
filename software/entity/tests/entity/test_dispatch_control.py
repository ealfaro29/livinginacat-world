import asyncio
import json
import threading
from contextlib import nullcontext
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from entity.contract.dto import AssistantMessage, ToolCall
from entity.core import Entity
from entity.core.orchestration.gestures import Tap
from entity.entity import dispatcher, pulse_hardware
from entity.entity.execution_control import TaskStopped
from entity.entity.tasks import Tasks


@pytest.fixture
def queue(tmp_path):
    return Tasks(tmp_path / "tasks.sqlite3")


RIG = NS(ready=True, hardware_ready=True, calibration=NS(precision_verified=True))


def reply(name, arguments=None):
    return AssistantMessage("", [ToolCall(name, name, arguments or {})], "tool_use")


def verified():
    return NS(
        content=[NS(type="text", text=json.dumps({"status": "done", "moved": True}))],
        is_error=False,
    )


def start_runner(queue, tools, provider=None):
    async def list_tools():
        return [
            NS(name=name, description="test tool", input_schema={}) for name in tools
        ]

    async def call_tool(name, arguments):
        if name == "entity_home_fast" and name not in tools:
            return NS(
                is_error=False, structured_content={"status": "done", "moved": False}
            )
        result = await tools[name](**arguments)
        if isinstance(result, dict):
            return NS(is_error=False, structured_content=result)
        return result

    async def execute(instructions, mcp):
        return await dispatcher.run_request(instructions, mcp, lambda: provider)

    return asyncio.create_task(
        dispatcher.run_next(
            queue, RIG, NS(list_tools=list_tools, call_tool=call_tool), execute
        )
    )


@pytest.mark.asyncio
async def test_pause_retains_provider_reply_and_history_and_excludes_paused_time(
    queue, monkeypatch
):
    task_id = queue.submit("Observá la pantalla", "web-pause")
    deciding, decided = asyncio.Event(), asyncio.Event()
    actions = []

    class Provider:
        async def chat(self, history, tools):
            if len(history) == 2:
                return reply("peek")
            if len(history) == 4:
                deciding.set()
                await decided.wait()
                return reply("tap")
            assert [history[index].tool_calls[0].name for index in (2, 4)] == [
                "peek",
                "tap",
            ]
            return reply("finish_task", {"outcome": "done", "summary": "Terminado"})

        async def aclose(self):
            pass

    @queue.track
    async def peek():
        actions.append("peek")
        return verified()

    @queue.track
    async def tap():
        actions.append("tap")
        return verified()

    monkeypatch.setattr(dispatcher, "ACTIVE_SECONDS", 0.25)
    runner = start_runner(queue, {"peek": peek, "tap": tap}, Provider())
    await asyncio.wait_for(deciding.wait(), 2)
    queue.control(task_id, "pause")
    decided.set()
    await asyncio.sleep(0.35)
    assert queue.control_state(task_id) == "paused"
    assert actions == ["peek"] and not runner.done()
    queue.control(task_id, "resume")
    assert await asyncio.wait_for(runner, 2)
    assert actions == ["peek", "tap"]
    assert queue.snapshot(operator=True)["last"]["result"] == "Terminado"


@pytest.mark.asyncio
@pytest.mark.parametrize("paused", [False, True])
async def test_stop_releases_queue_while_provider_is_still_closing(queue, paused):
    task_id = queue.submit("Inspeccionar", "web-stop-model")
    next_id = queue.submit("Siguiente", "web-stop-next")
    deciding, release, closed = asyncio.Event(), asyncio.Event(), asyncio.Event()
    actions = []

    class Provider:
        async def chat(self, history, tools):
            deciding.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                # An upstream transport may deliver a result after cancellation.
                await release.wait()
                return reply("tap")

        async def aclose(self):
            closed.set()

    @queue.track
    async def tap():
        actions.append("tap")
        return verified()

    runner = start_runner(queue, {"tap": tap}, Provider())
    try:
        await asyncio.wait_for(deciding.wait(), 2)
        if paused:
            queue.control(task_id, "pause")
        queue.control(task_id, "stop")
        assert await asyncio.wait_for(runner, 2)
        last = queue.snapshot(operator=True)["last"]
        assert (last["state"], last["result"]) == ("cancelled", "@operator_stopped")
        assert queue.claim_due()["id"] == next_id
    finally:
        release.set()
    await asyncio.wait_for(closed.wait(), 2)
    assert actions == []


@pytest.mark.asyncio
@pytest.mark.parametrize("command", ["stop", "resume"])
async def test_fast_navigation_pauses_before_contact_during_preflight(queue, command):
    task_id = queue.submit("Abrí Fotos y volvé a Inicio", "web-stop-fast")
    preflight, inspect = threading.Event(), threading.Event()
    controller = Entity()
    controller.rig = Mock(assert_locked=Mock())
    controller._press = Mock()
    opened = []
    homes = []

    @queue.track
    async def entity_open_photos_fast():
        def navigate():
            opened.append(True)
            preflight.set()
            assert inspect.wait(2)
            controller._execute(Tap([0.1, 0.1, 0.2, 0.2]))

        await asyncio.to_thread(navigate)
        return {"status": "done", "moved": True}

    @queue.track
    async def entity_home_fast(observe_only=False):
        if not observe_only:
            homes.append(True)
        return {"status": "done", "moved": not observe_only}

    runner = start_runner(
        queue,
        {
            "entity_open_photos_fast": entity_open_photos_fast,
            "entity_home_fast": entity_home_fast,
        },
    )
    assert await asyncio.to_thread(preflight.wait, 2)
    queue.control(task_id, "pause")
    assert queue.control_state(task_id) == "pausing"
    inspect.set()
    assert (
        await asyncio.wait_for(queue.wait_control_change(task_id, "pausing"), 2)
        == "paused"
    )
    controller._press.assert_not_called()
    assert not homes
    queue.control(task_id, command)
    assert await asyncio.wait_for(runner, 2)
    assert opened == [True]
    assert (
        controller._press.call_count == len(homes) == (1 if command == "resume" else 0)
    )
    assert queue.snapshot()["last"]["state"] == (
        "done" if command == "resume" else "cancelled"
    )


@pytest.mark.asyncio
async def test_stop_waits_for_active_gesture_but_never_starts_the_next_one(queue):
    task_id = queue.submit("Abrí Fotos y volvé a Inicio", "web-stop-moving")
    queued = queue.submit("Esperar", "web-stop-queued")
    moving, finish = asyncio.Event(), asyncio.Event()
    steps = []

    @queue.track
    async def entity_open_photos_fast():
        steps.append("moving")
        moving.set()
        await finish.wait()
        steps.append("parked")
        return verified()

    @queue.track
    async def entity_home_fast():
        steps.append("home")
        return verified()

    runner = start_runner(
        queue,
        {
            "entity_open_photos_fast": entity_open_photos_fast,
            "entity_home_fast": entity_home_fast,
        },
    )
    await asyncio.wait_for(moving.wait(), 2)
    queue.control(task_id, "pause")
    assert queue.control_state(task_id) == "pausing"
    queue.control(task_id, "stop")
    assert queue.control_state(task_id) == "stopping"
    await asyncio.sleep(0)
    assert queue.claim_due() is None
    assert steps == ["moving"] and not runner.done()
    finish.set()
    assert await asyncio.wait_for(runner, 2)
    assert steps == ["moving", "parked"] and not queue.lock.locked()
    assert queue.snapshot()["last"]["state"] == "cancelled"
    assert queue.claim_due()["id"] == queued


@pytest.mark.asyncio
async def test_active_timeout_still_expires_and_closes_provider(queue, monkeypatch):
    queue.submit("Observar", "web-timeout")
    closed = asyncio.Event()

    class Provider:
        async def chat(self, history, tools):
            await asyncio.Event().wait()

        async def aclose(self):
            closed.set()

    monkeypatch.setattr(dispatcher, "ACTIVE_SECONDS", 0.1)
    assert await asyncio.wait_for(start_runner(queue, {}, Provider()), 2)
    last = queue.snapshot(operator=True)["last"]
    assert (last["state"], last["result"]) == ("failed", "@limit")
    assert closed.is_set()


@pytest.mark.asyncio
async def test_stop_during_pulse_strike_blocks_the_next_target_in_the_same_tool(
    queue, monkeypatch
):
    tid = queue.enqueue("Pulso", "pulse-simulation")["id"]
    await queue.start(tid)
    arm = Mock()
    rig = Mock(ready=True, origin_pinned=True)
    rig.require_arm.return_value = arm
    rig.engaged.return_value = nullcontext()
    rig.assistive_touch.overlaps_at.return_value = False
    first_contact, complete = threading.Event(), threading.Event()
    phone = {"phase": "playing", "hits": 0, "misses": 0, "accepting": True}

    def strike(*, duration):
        first_contact.set()
        assert complete.wait(2)
        phone["hits"] += 1

    arm.tap.side_effect = strike
    monkeypatch.setattr(pulse_hardware, "next_target", lambda *_: (0.4, 0.5))

    @queue.track
    async def entity_play_pulse():
        return await asyncio.to_thread(pulse_hardware.play_physical, rig, phone.copy)

    run = asyncio.create_task(entity_play_pulse())
    assert await asyncio.to_thread(first_contact.wait, 2)
    queue.control(tid, "stop")
    assert queue.control_state(tid) == "stopping"
    complete.set()
    with pytest.raises(TaskStopped):
        await asyncio.wait_for(run, 2)
    arm.tap.assert_called_once()
    rig.move_to_bbox_center.assert_called_once()
    assert queue.snapshot()["last"]["state"] == "cancelled"
