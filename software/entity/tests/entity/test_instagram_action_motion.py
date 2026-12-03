from contextlib import nullcontext
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from entity.common.bbox import center_of, validate_bbox
from entity.core.orchestration import orchestrator
from entity.core.server.tools import register
from entity.entity import action_memory
from entity.entity.execution_control import TaskStopped
from entity.entity.tasks import Tasks


@pytest.fixture
def phone(monkeypatch):
    # Exercise the real gesture primitive, substituting only the rig and its arm.
    controller = object.__new__(orchestrator.Entity)
    rig = controller.rig = Mock(ready=True, hardware_ready=True, origin_pinned=True)
    rig.calibration.precision_verified = True
    rig.locked.return_value = nullcontext()
    rig.require_assistive_touch.return_value.overlaps_at.return_value = False
    controller._validator = Mock()
    points = {"instagram_dock": (0.7, 0.92), "new_post": (0.51, 0.65)}
    load = Mock(return_value=NS(points=points, revision="revision-a"))
    gate = Mock()
    clock = Mock()
    clock.time.return_value = 101.0
    clock.monotonic.return_value = 5.0
    changed = Mock(return_value=False)
    monkeypatch.setattr(action_memory, "load_action", load)
    monkeypatch.setattr(orchestrator, "before_gesture", gate)
    monkeypatch.setattr(orchestrator, "time", clock)
    return NS(
        rig=rig,
        arm=rig.require_arm.return_value,
        points=points,
        clock=clock,
        load=load,
        gate=gate,
        changed=changed,
        run=lambda: controller.entity_replay_instagram_post(
            "revision-a", 100.0, changed
        ),
    )


def test_pair_uses_current_rig_for_both_learned_points_without_a_camera(phone):
    assert phone.run() == {"status": "executed", "moved": True}
    targets = [args.args[0] for args in phone.rig.move_to_bbox_center.call_args_list]
    assert [center_of(validate_bbox(box)) for box in targets] == list(
        phone.points.values()
    )
    assert [c[0] for c in phone.arm.method_calls] == [
        "long_press",
        "wait_idle",
        "tap",
        "wait_idle",
    ]
    assert phone.gate.call_count == 2
    phone.load.assert_called_once_with(action_memory.INSTAGRAM_NEW_POST)
    phone.clock.sleep.assert_called_once_with(0.35)
    phone.rig.park.assert_called_once()
    phone.rig.require_cam.assert_not_called()


@pytest.mark.parametrize(
    "condition",
    [
        "revision",
        "coordinates",
        "overlay",
        "stale",
        "future",
        "calibration",
        "interrupted",
    ],
)
def test_unavailable_pair_never_moves_or_parks(phone, condition):
    if condition == "revision":
        phone.load.return_value.revision = "replacement"
    elif condition == "coordinates":
        phone.load.return_value = None
    elif condition == "overlay":
        # Check the future menu target before touching the Dock.
        phone.rig.require_assistive_touch.return_value.overlaps_at.side_effect = [
            False,
            True,
        ]
    elif condition == "stale":
        phone.clock.time.return_value = 148.0
    elif condition == "future":
        phone.clock.time.return_value = 99.0
    elif condition == "calibration":
        phone.rig.origin_pinned = False
    else:
        phone.changed.return_value = True
    assert phone.run() == {"status": "unavailable", "moved": False}
    phone.rig.begin_motion_locked.assert_not_called()
    phone.rig.move_to_bbox_center.assert_not_called()
    phone.rig.park.assert_not_called()


@pytest.mark.parametrize("cause", ["pause_resume", "delay", "controller_error", "stop"])
def test_interrupted_menu_never_taps_or_repeats_the_hold(phone, cause):
    if cause == "pause_resume":
        phone.changed.side_effect = [False, True]
    elif cause == "delay":
        phone.clock.monotonic.side_effect = [5.0, 15.0]
    elif cause == "controller_error":
        phone.arm.long_press.side_effect = TimeoutError("controller timed out")
    else:
        phone.gate.side_effect = [None, TaskStopped()]
    if cause == "stop":
        with pytest.raises(TaskStopped):
            phone.run()
    else:
        assert phone.run() == {"status": "uncertain", "moved": True}
    phone.arm.long_press.assert_called_once()
    phone.arm.tap.assert_not_called()
    phone.rig.park.assert_called_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("instructions", "allowed"),
    [("Abrí un nuevo post en Instagram", True), ("open @someone on Instagram", False)],
)
async def test_mcp_scope_and_receipt(tmp_path, instructions, allowed):
    tasks = Tasks(tmp_path / "tasks.db")
    tasks.submit(instructions, "composer-test")
    task = tasks.claim_due()
    controller = Mock()
    controller.entity_replay_instagram_post.return_value = {
        "status": "executed",
        "moved": True,
    }
    mcp = MCPServer("test")
    register(mcp, controller, tasks)
    args = {"revision": "a", "home_observed_after": 100.0}
    # A second client cannot enter a task owned by the dispatcher.
    with pytest.raises(ToolError):
        await mcp.call_tool("entity_replay_instagram_post", args)
    with tasks.executing_web(task["id"]):
        reply = await mcp.call_tool("entity_replay_instagram_post", args)
    if allowed:
        assert reply.structured_content == {"status": "executed", "moved": True}
        controller.entity_replay_instagram_post.assert_called_once()
        revision, stamp, changed = (
            controller.entity_replay_instagram_post.call_args.args
        )
        assert (revision, stamp, changed()) == ("a", 100.0, False)
        tasks.control(task["id"], "pause")
        tasks.control(task["id"], "resume")
        assert changed()
    else:
        assert reply.structured_content == {"status": "unavailable", "moved": False}
        controller.entity_replay_instagram_post.assert_not_called()
