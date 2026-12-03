import asyncio
import base64
import sqlite3
import threading
import time
from contextlib import closing, nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from entity.core.hardware.frame_reader import PublishedFrame
from entity.core.orchestration.orchestrator import Entity
from entity.core.server.tools import register
from entity.core.vision.util import encode_jpeg
from entity.entity import home
from entity.entity.tasks import Tasks


class ToolRegistry:
    def __init__(self):
        self.calls = {}

    def tool(self, **kwargs):
        def register_tool(fn):
            self.calls[fn.__name__] = fn
            return fn

        return register_tool


def observed(value, stamp=None):
    frame = np.full((48, 24, 3), value, np.uint8)
    return PublishedFrame(frame, time.time() if stamp is None else stamp)


@pytest.mark.asyncio
async def test_registered_fast_and_normal_tools_record_their_actual_observations(
    tmp_path, monkeypatch
):
    tasks = Tasks(tmp_path / "tasks.sqlite3")
    tid = tasks.submit("Fotos e Inicio", "camera-test")
    tasks.claim_due()
    controller = Entity()
    rig = Mock(ready=True, transforms=None, assert_locked=Mock())
    rig.engaged.return_value = nullcontext()
    controller.rig = controller.perception._rig = rig
    camera = rig.require_cam.return_value
    colors = iter([35, 35, 85, 105, 135])
    camera.wait_frames.return_value = True
    camera.snapshot_with_time.side_effect = lambda: observed(next(colors))
    controller._observer._park = rig.park
    controller._observer.PEEK_BLUR_THRESHOLD = 0
    controller._observer.GRAB_BLUR_THRESHOLD = 0
    controller._observer.GESTURE_SETTLE_SECONDS = 0
    controller._observer._needs_fix = lambda report: False
    # Make the camera image and the model-facing annotated JPEG visibly different.
    monkeypatch.setattr(
        controller.perception, "detect", lambda frame: ("", 255 - frame)
    )
    monkeypatch.setattr(controller, "_press", lambda *_: None)
    monkeypatch.setattr(home, "_references", lambda *args: [object()])
    monkeypatch.setattr(home, "matches_home", lambda *args: True)
    rig.take_screenshot.return_value = encode_jpeg(observed(125).frame)
    mcp = ToolRegistry()
    register(mcp, controller, tasks)

    with tasks.executing_web(tid):
        result = await mcp.calls["entity_home_fast"]()
        assert result["status"] == "done" and not result["moved"]
        peek = await mcp.calls["peek"]()
        tap = await mcp.calls["tap"]([0.2, 0.2, 0.3, 0.3])
        screenshot = await mcp.calls["screenshot"]()
        await tasks.finish(tid, "done")

    entries = tasks.camera_feed.snapshot()["entries"]
    photos = [entry for entry in entries if entry["kind"] == "action"]
    assert [entry["action"] for entry in photos] == [
        "screenshot",
        "tap",
        "tap",
        "peek",
        "entity_home_fast",
        "entity_home_fast",
    ]
    for entry in photos:
        assert entry["task_title"] == "Fotos e Inicio" and entry["task_id"] == tid
        assert entry["captured_at"] <= entry["ended_at"]
        assert tasks.camera_feed.image(entry["id"]).startswith(b"\xff\xd8")
    for reply, photo in ((screenshot, photos[0]), (tap, photos[1]), (peek, photos[3])):
        returned = next(
            part for part in reply if getattr(part, "type", None) == "image"
        )
        assert tasks.camera_feed.image(photo["id"]) == base64.b64decode(returned.data)
    assert len({entry["action_id"] for entry in photos}) == 4
    assert camera.snapshot_with_time.call_count == 5
    assert rig.take_screenshot.call_count == 1


@pytest.mark.asyncio
async def test_initial_idle_reuses_latest_completed_task_and_takes_one_passive_picture(
    tmp_path,
):
    tasks = Tasks(tmp_path / "tasks.sqlite3")
    finished = round(time.time()) - 500
    tid = tasks.submit("Old task", "old-request")
    with closing(sqlite3.connect(tasks.path)) as db, db:
        db.execute(
            "UPDATE tasks SET state='done',finished_at=? WHERE id=?", (finished, tid)
        )
    cancelled = tasks.submit("Waiting only", "cancelled-request")
    tasks.remove_waiting(cancelled)
    tasks.recover()
    sample = observed(130)
    camera = SimpleNamespace(published_preview=Mock(return_value=sample))
    # No arm, capture stream, or hardware locking API is available on this rig.
    rig = SimpleNamespace(cam=camera, transforms=None, ready=True)
    await tasks.update_idle_image(rig)
    await tasks.update_idle_image(rig)
    resumed = Tasks(tasks.path)
    resumed.recover()
    await resumed.update_idle_image(rig)

    [entry] = resumed.camera_feed.snapshot()["entries"]
    assert entry["kind"] == "idle" and entry["ended_at"] is None
    assert (
        entry["started_at"] == finished and entry["captured_at"] == sample.published_at
    )
    assert camera.published_preview.call_count == 1

    new_task = resumed.enqueue("New task", "external-test")
    await resumed.start(new_task["id"])
    await resumed.update_idle_image(rig)
    assert camera.published_preview.call_count == 1
    await resumed.finish(new_task["id"], "done")
    camera.published_preview.return_value = observed(150)
    await resumed.update_idle_image(rig)
    assert camera.published_preview.call_count == 2
    newest, original = resumed.camera_feed.snapshot()["entries"]
    assert newest["id"] != original["id"] and original["ended_at"] is not None


@pytest.mark.asyncio
async def test_idle_sample_arriving_during_task_is_discarded(tmp_path):
    tasks = Tasks(tmp_path / "tasks.sqlite3")
    tasks.recover()
    camera_entered, continue_capture = threading.Event(), threading.Event()

    def delayed_publication():
        camera_entered.set()
        assert continue_capture.wait(3)
        return observed(80)

    rig = SimpleNamespace(
        cam=SimpleNamespace(published_preview=delayed_publication),
        ready=True,
        transforms=None,
    )
    tick = asyncio.create_task(tasks.update_idle_image(rig))
    try:
        assert await asyncio.to_thread(camera_entered.wait, 3)
        tid = tasks.submit("Starting during idle", "camera-overlap")
        assert tasks.claim_due()["id"] == tid
    finally:
        continue_capture.set()
        await tick
    assert tasks.camera_feed.snapshot()["entries"] == []
    with closing(sqlite3.connect(tasks.camera_feed.path)) as db:
        idle_end, captured_at = db.execute(
            """SELECT ended_at,captured_at FROM periods
               JOIN observations ON period_id=periods.id WHERE kind='idle'"""
        ).fetchone()
    assert idle_end is not None and captured_at is None


@pytest.mark.asyncio
async def test_sheared_camera_target_matches_tap_and_history_including_idle(
    tmp_path, monkeypatch
):
    import cv2

    from entity.common.bbox import center_of
    from entity.common.listing import Element, decode_elements, format_elements
    from entity.core.calibration.transforms import ScreenTransforms
    from entity.core.vision.util import decode_image

    # Screen-right/left no longer line up in the raw optical crop. A lower-left
    # control in particular would land several mm to the right if tapped as-is.
    camera = np.array([[0.67, 0.17, 0.06], [-0.04, 0.76, 0.15]])
    arm = np.array([[60, 0, -30], [0, 130, -65]])
    transform = ScreenTransforms(arm, camera, (300, 600))
    target = (0.11, 0.88)
    raw = np.full((600, 300, 3), 110, np.uint8)
    cv2.circle(raw, transform.pct_to_cam_pixel(*target), 4, (255, 255, 255), -1)
    native = np.full((400, 200, 3), 110, np.uint8)
    cv2.circle(native, (146, 80), 4, (255, 255, 255), -1)

    def center(frame):
        ys, xs = np.where(frame[:, :, 0] > 210)
        h, w = frame.shape[:2]
        return (float(xs.mean() / w), float(ys.mean() / h))

    def detect(frame):
        x, y = center(frame)
        box = (x - 0.01, y - 0.01, x + 0.01, y + 0.01)
        row = Element(1, "icon", "", box, 1.0)
        return format_elements([row]), frame

    tasks = Tasks(tmp_path / "tasks.sqlite3")
    tid = tasks.submit("Verificar posición", "camera-geometry")
    tasks.claim_due()
    controller = Entity()
    rig = Mock(ready=True, transforms=transform, assert_locked=Mock())
    rig.calibration.screen_dimension = {"width": 200, "height": 400}
    rig.calibration.viewport_shift = None
    rig.engaged.return_value = nullcontext()
    rig.locked.return_value = nullcontext()
    rig.require_cam.return_value.wait_frames.return_value = True
    rig.require_cam.return_value.snapshot_with_time.side_effect = lambda: PublishedFrame(raw, time.time())
    rig.take_screenshot.return_value = encode_jpeg(native)
    controller.rig = controller.perception._rig = rig
    controller._observer._park = rig.park
    controller._observer.PEEK_BLUR_THRESHOLD = controller._observer.GRAB_BLUR_THRESHOLD = 0
    controller._observer.GESTURE_SETTLE_SECONDS = 0
    controller._observer._needs_fix = lambda _: False
    monkeypatch.setattr(controller.perception, "detect", detect)
    monkeypatch.setattr(home, "load_shortcut_memory", lambda: None)
    monkeypatch.setattr(home, "_references", lambda *_: [])
    pressed = Mock()
    monkeypatch.setattr(controller, "_press", pressed)
    mcp = ToolRegistry()
    register(mcp, controller, tasks)

    def reply_center(reply):
        image = next(part for part in reply if getattr(part, "type", None) == "image")
        return center(decode_image(base64.b64decode(image.data)))

    with tasks.executing_web(tid):
        peek = await mcp.calls["peek"]()
        box = list(decode_elements(peek[1])[0].bbox)
        assert center_of(box) == pytest.approx(target, abs=0.008)
        assert reply_center(peek) == pytest.approx(center_of(box), abs=0.003)
        tap = await mcp.calls["tap"](box)
        pressed.assert_called_once_with(box, "tap")
        assert reply_center(tap) == pytest.approx(center_of(box), abs=0.003)
        unknown = await mcp.calls["entity_home_fast"](observe_only=True)
        assert unknown["status"] == "unknown" and not unknown["moved"]
        fallback = decode_image(base64.b64decode(unknown["view_jpeg"]))
        assert center(fallback) == pytest.approx(target, abs=0.008)
        screenshot = await mcp.calls["screenshot"]()
        assert reply_center(screenshot) == pytest.approx((0.73, 0.2), abs=0.003)
        await tasks.finish(tid, "done")

    rig.cam.published_preview.return_value = PublishedFrame(raw, time.time())
    await tasks.update_idle_image(rig)
    entries = tasks.camera_feed.snapshot()["entries"]
    assert any(e["kind"] == "idle" and e["captured_at"] is not None for e in entries)
    for entry in entries:
        expected = (0.73, 0.2) if entry["action"] == "screenshot" else target
        pixels = decode_image(tasks.camera_feed.image(entry["id"]))
        assert pixels.shape[1] / pixels.shape[0] == pytest.approx(0.5, abs=0.004)
        assert center(pixels) == pytest.approx(expected, abs=0.008)
