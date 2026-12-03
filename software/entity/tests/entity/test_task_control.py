import asyncio
import sqlite3
from contextlib import closing

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from entity.entity.tasks import QueueError, Tasks, TaskStopped


@pytest.fixture
def jobs(tmp_path):
    return Tasks(tmp_path / "tasks.sqlite3")


@pytest.mark.asyncio
async def test_pause_drain_resume_is_scoped_to_the_same_external_task(jobs):
    tid = jobs.enqueue("One", "external-one")["id"]
    await jobs.start(tid)
    entered, release = asyncio.Event(), asyncio.Event()

    @jobs.track
    async def tap():
        entered.set()
        await release.wait()
        return "landed"

    action = asyncio.create_task(tap())
    await entered.wait()
    jobs.control(tid, "pause")
    jobs.control(tid, "pause")
    assert jobs.snapshot()["current"]["control"] == "pausing"
    assert not action.done()
    release.set()
    assert await action == "landed"
    assert jobs.snapshot(operator=True)["current"]["control"] == "paused"
    assert jobs.snapshot()["action"] is None
    with pytest.raises(ToolError, match="paused"):
        await tap()
    with pytest.raises(ToolError, match="paused"):
        await jobs.finish(tid, "done")
    jobs.control(tid, "resume")
    jobs.control(tid, "resume")
    assert await tap() == "landed"
    assert (await jobs.finish(tid, "done"))["state"] == "done"


@pytest.mark.asyncio
async def test_stop_after_admitted_action_even_when_caller_disconnects(jobs):
    first = jobs.enqueue("One", "one")["id"]
    second = jobs.submit("Two", "second-task")
    await jobs.start(first)
    started, release = asyncio.Event(), asyncio.Event()
    physical_exits = []

    @jobs.track
    async def swipe():
        started.set()
        await release.wait()
        physical_exits.append(first)

    client = asyncio.create_task(swipe())
    await started.wait()
    jobs.control(first, "pause")
    jobs.control(first, "stop")
    jobs.control(first, "stop")
    assert jobs.snapshot()["current"]["control"] == "stopping"
    with pytest.raises(QueueError):
        jobs.control(first, "resume")
    assert jobs.claim_due() is None
    client.cancel()
    with pytest.raises(asyncio.CancelledError):
        await client
    finish = asyncio.create_task(jobs.finish(first, "done"))
    await asyncio.sleep(0)
    assert not finish.done()
    release.set()
    assert (await finish)["state"] == "cancelled"
    assert physical_exits == [first]
    assert jobs.snapshot(operator=True)["last"]["result"] == "@operator_stopped"
    assert jobs.claim_due()["id"] == second
    jobs.control(first, "stop")
    for operation in ("pause", "resume"):
        with pytest.raises(QueueError):
            jobs.control(first, operation)
    assert jobs.snapshot()["current"]["control"] == "running"


@pytest.mark.asyncio
async def test_safe_point_inside_tool_waits_without_losing_lease_or_history(jobs):
    tid = jobs.submit("Held in recognition", "web-boundary")
    jobs.claim_due()
    recognized, before_motion = asyncio.Event(), asyncio.Event()
    contacts = []

    @jobs.track
    async def navigate():
        recognized.set()
        await before_motion.wait()
        await jobs.before_gesture(tid)
        contacts.append("tap")

    with jobs.executing_web(tid):
        action = asyncio.create_task(navigate())
        await recognized.wait()
        jobs.control(tid, "pause")
        before_motion.set()
        assert (
            await asyncio.wait_for(jobs.wait_control_change(tid, "pausing"), 1)
            == "paused"
        )
        jobs.control(tid, "pause")
        assert contacts == [] and jobs.lock.locked() and not action.done()
        jobs.control(tid, "stop")
        with pytest.raises(TaskStopped):
            await action
        assert (await jobs.finish(tid, "cancelled"))["state"] == "cancelled"
    assert contacts == []


@pytest.mark.asyncio
async def test_web_finish_waits_for_resume_or_stop_without_replaying(jobs):
    for command, expected in (("resume", "done"), ("stop", "cancelled")):
        tid = jobs.submit("Waiting for result", "finish-" + command)
        jobs.claim_due()
        jobs.control(tid, "pause")
        with jobs.executing_web(tid):
            close = asyncio.create_task(jobs.finish(tid, "done", "original result"))
            await asyncio.sleep(0)
            assert not close.done() and not jobs.lock.locked()
            jobs.control(tid, command)
            assert (await asyncio.wait_for(close, 1))["state"] == expected
        result = jobs.snapshot(operator=True)["last"]["result"]
        assert result == (
            "original result" if command == "resume" else "@operator_stopped"
        )


@pytest.mark.asyncio
async def test_a_stopped_web_context_cannot_act_on_the_next_mcp_lease(jobs):
    tid = jobs.submit("Web", "old-web-lease")
    jobs.claim_due()
    external = jobs.enqueue("External", "next-external")["id"]

    @jobs.track
    async def tap():
        pytest.fail("The old web runner borrowed the new external task")

    with jobs.executing_web(tid):
        jobs.control(tid, "stop")
        await jobs.start(external)
        with pytest.raises(ToolError):
            await tap()
        with pytest.raises(TaskStopped):
            await jobs.checkpoint(tid)
    assert jobs.snapshot()["current"]["id"] == external


@pytest.mark.asyncio
async def test_recovery_closes_stopping_and_interrupts_paused_without_replay(jobs):
    tid = jobs.submit("An in-flight gesture", "before-restart")
    jobs.claim_due()
    with closing(sqlite3.connect(jobs.path)) as db, db:
        db.execute("UPDATE tasks SET control='stopping' WHERE id=?", (tid,))
    reopened = Tasks(jobs.path)
    reopened.recover()
    assert reopened.snapshot(operator=True)["last"]["result"] == "@operator_stopped"
    tid = reopened.submit("Paused before restart", "paused-restart")
    reopened.claim_due()
    reopened.control(tid, "pause")
    reopened.recover()
    assert reopened.snapshot()["last"]["state"] == "interrupted"
    assert reopened.claim_due() is None


def test_recovery_uses_operator_stop_timestamp_even_on_a_pre_control_record(jobs):
    stopped = jobs.submit("Explicit stop", "legacy-stopped")
    removed = jobs.submit("Removed before running", "legacy-removed")
    with closing(sqlite3.connect(jobs.path)) as db, db:
        db.execute(
            "UPDATE tasks SET state='cancelled',result='@operator_stopped',finished_at=70 WHERE id=?",
            (stopped,),
        )
        db.execute(
            "UPDATE tasks SET state='cancelled',finished_at=80 WHERE id=?", (removed,)
        )
    jobs.recover()
    [idle] = jobs.camera_feed.snapshot()["entries"]
    assert idle["kind"] == "idle" and idle["started_at"] == 70


@pytest.mark.parametrize("invalid", [True, "", 0, -1, 2**63])
def test_invalid_ids_do_not_act_on_the_current_task(jobs, invalid):
    tid = jobs.submit("Active", "exact-id-test")
    jobs.claim_due()
    with pytest.raises(QueueError) as error:
        jobs.control(invalid, "stop")
    assert error.value.status == 400
    assert jobs.snapshot()["current"]["id"] == tid
