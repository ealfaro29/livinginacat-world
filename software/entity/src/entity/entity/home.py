"""Verify explicit, single-gesture navigation on an enrolled iPhone."""

import base64
import hashlib
import json
import logging
import re
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from entity.common import paths
from entity.core.orchestration.gestures import HOME_SCREEN, Tap
from entity.core.orchestration.rig import TOOL_LOCK_WAIT_SECONDS
from entity.core.vision.preprocess import resize_to_max_edge, screen_to_crop_affine
from entity.core.vision.util import encode_jpeg
from entity.entity.camera_activity import observe_returned_view, optical_view
from entity.entity.execution_control import (
    TaskStopped,
    before_gesture,
    current_execution,
)
from entity.entity.home_vision import (
    matches_app_reference,
    matches_home,
    matches_moving_app,
)
from entity.entity.shortcut_memory import load_shortcut_memory

log = logging.getLogger(__name__)


def _references(directory: Path, pattern: str) -> list:
    return [
        image
        for path in sorted(directory.glob(pattern))
        if (image := cv2.imread(str(path), cv2.IMREAD_COLOR)) is not None
    ]


def _app_states(directory: Path, prefix: str = "app-") -> list[list]:
    states = [[image] for image in _references(directory, prefix + "*.jpg")]
    for group in sorted(directory.glob(prefix + "*")):
        if group.is_dir():
            images = _references(group, "*.jpg")
            if 3 <= len(images) <= 8:
                states.append(images)
    return states


def _in_app(frame, state):
    if len(state) == 1:
        return matches_app_reference(frame, state[0])
    return matches_moving_app(frame, state)


def _fresh_frame(camera, capture):
    if not camera.wait_frames(2, timeout=1.2):
        return None
    return capture().frame


def _report(operation, started, status, moved, view=None):
    elapsed = round((time.monotonic() - started) * 1000)
    log.info("%s status=%s moved=%s elapsed_ms=%d", operation, status, moved, elapsed)
    report = {"status": status, "moved": moved, "elapsed_ms": elapsed}
    if status == "unknown" and view is not None:
        jpeg = encode_jpeg(resize_to_max_edge(optical_view(view), 900), quality=80)
        observe_returned_view(jpeg)
        report["view_jpeg"] = base64.b64encode(jpeg).decode("ascii")
    return report


def _settled_home(next_frame, at_home):
    deadline = time.monotonic() + 2.5
    previous_match = False
    after = None
    while time.monotonic() < deadline:
        after = next_frame()
        match = at_home(after)
        if match and previous_match:
            return "done", None
        previous_match = match
    return "unknown", after


def _terminal_profile_reference():
    execution = current_execution()
    if execution is None or execution.terminal_profile_at is None:
        return None
    stamp = execution.terminal_profile_at
    execution.terminal_profile_at = None
    if not 0 <= time.time() - stamp <= 20:
        return None
    try:
        raw = execution.tasks.camera_feed.final_action_image(execution.task_id, stamp)
    except sqlite3.Error:
        return None
    if not raw:
        return None
    image = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
    return (stamp, image) if image is not None else None


def _close_verified_profile(
    rig, capture, admitted_execute, memory, reference, started, *, capture_glass=None
):
    stamp, profile_image = reference
    with rig.locked(wait_seconds=TOOL_LOCK_WAIT_SECONDS):
        if not (rig.ready and rig.origin_pinned and rig.calibration.precision_verified):
            return None
        camera = rig.require_cam()
        before_gesture()
        if not camera.wait_frames(2, timeout=1.2):
            return None
        # The profile evidence and this new photo must use the same glass axes.
        # Stored Home icon templates still match the historical optical crop.
        sample = (capture_glass or capture)()
        if not matches_app_reference(sample.frame, profile_image):
            return None
        # Admission can wait for an operator pause. Recheck the age at the final
        # boundary and never queue a second admission between the check and swipe.
        before_gesture()
        now = time.time()
        if not (0 <= now - sample.published_at <= 1 and stamp < sample.published_at and now - stamp <= 20):
            return None
        rig.begin_motion_locked()
        try:
            for step in HOME_SCREEN:
                admitted_execute(step)
        finally:
            rig.park()
        last_seen = time.time()

        def after_swipe():
            nonlocal last_seen
            if not camera.wait_frames(2, timeout=1.2):
                return None
            sample = capture()
            if not last_seen < sample.published_at <= time.time():
                return None
            last_seen = sample.published_at
            return sample.frame

        status, last = _settled_home(after_swipe, memory.matches)
        return _report("entity.home.verified_profile", started, status, True, last)


def return_home(
    rig, capture, execute, *, observe_only=False, admitted_execute=None, capture_glass=None
) -> dict:
    started = time.monotonic()
    moved = False

    def result(status, view=None):
        return _report("entity.home", started, status, moved, view)

    directory = paths.calibration_dir() / "home-views"
    memory = load_shortcut_memory()
    homes = [] if memory else _references(directory, "home-*.jpg")
    if not (memory or homes or observe_only):
        return result("unavailable")
    if not (rig.ready and rig.origin_pinned and rig.calibration.precision_verified):
        raise RuntimeError("Home requires a ready, calibrated phone rig")

    if not observe_only and memory is not None and admitted_execute is not None:
        reference = _terminal_profile_reference()
        if reference is not None:
            closed = _close_verified_profile(
                rig, capture, admitted_execute, memory, reference, started, capture_glass=capture_glass
            )
            if closed is not None:
                return closed

    # The passive confirmation must never run engaged()'s automatic park.
    bracket = rig.locked if observe_only else rig.engaged
    with bracket(wait_seconds=TOOL_LOCK_WAIT_SECONDS):
        camera = rig.require_cam()

        def next_frame():
            return _fresh_frame(camera, capture)

        def at_home(frame):
            return (
                memory.matches(frame)
                if memory
                else any(matches_home(frame, ref) for ref in homes)
            )

        before_gesture()
        if not observe_only:
            rig.park()
        before = next_frame()
        if at_home(before):
            confirmed = next_frame()
            return result("done" if at_home(confirmed) else "unknown", confirmed)
        if observe_only:
            return result("unknown", before)
        # A failed Home match is also possible on another Home page or a dialog.
        # Only a separately enrolled, visible app state permits the edge gesture.
        matches = (state for state in _app_states(directory) if _in_app(before, state))
        first = next(matches, None)
        if first is None:
            return result("unknown", before)
        confirmed = next_frame()
        if at_home(confirmed) or not (
            _in_app(confirmed, first)
            or any(_in_app(confirmed, state) for state in matches)
        ):
            return result("unknown", confirmed)

        moved = True
        log.info(
            "entity.home gesture_start elapsed_ms=%d",
            round((time.monotonic() - started) * 1000),
        )
        for step in HOME_SCREEN:
            execute(step)
        rig.park()
        # Two consecutive matching, fresh observations let a settled UI finish
        # promptly. A slow animation or different Home layout uses full vision.
        status, last = _settled_home(next_frame, at_home)
        return result(status, last)


def tap_home_shortcut(rig, capture, press, label: str) -> dict:
    """Press the enrolled screen coordinate using the active arm calibration."""
    from entity.common.bbox import center_of

    with rig.locked(wait_seconds=TOOL_LOCK_WAIT_SECONDS):
        if not (rig.ready and rig.origin_pinned and rig.calibration.precision_verified):
            return {"status": "unavailable", "moved": False}
        memory = load_shortcut_memory()
        box = memory.icon_box(label) if memory else None
        if box is None:
            return {"status": "unavailable", "moved": False}
        if rig.require_assistive_touch().overlaps_at(*center_of(box)):
            return {"status": "occluded", "moved": False}

        before_gesture()
        camera = rig.require_cam()
        if not camera.wait_frames(2, timeout=1.2):
            return {"status": "unavailable", "moved": False}
        sample = capture()
        if not memory.matches(sample.frame):
            return {"status": "wrong_page", "moved": False}
        # A pause between the camera check and admission can age this result.
        before_gesture()
        if not 0 <= time.time() - sample.published_at <= 2:
            return {"status": "wrong_page", "moved": False}
        rig.begin_motion_locked()
        try:
            try:
                press(list(box), "home_shortcut_tap")
            finally:
                rig.park()
        except TaskStopped:
            raise
        except (RuntimeError, OSError):
            # A controller timeout can follow an actual contact. Never replay it.
            log.exception("Unconfirmed Home shortcut tap: %s", label)
            return {"status": "uncertain", "moved": True}
        return {"status": "tapped", "moved": True}


@dataclass(frozen=True)
class PhotosTarget:
    layout: np.ndarray
    center: tuple[float, float]
    icon: np.ndarray


def _icon_patch(frame, center):
    # A square inside the app icon excludes neighboring Dock icons. Scale
    # from glass width because the icon has the same size along both axes.
    height, width = frame.shape[:2]
    x, y = center[0] * width, center[1] * height
    radius = round(0.06 * width)
    if (
        radius < 5
        or x < radius
        or y < radius
        or x + radius >= width
        or y + radius >= height
    ):
        return None
    patch = cv2.getRectSubPix(frame, (2 * radius, 2 * radius), (x, y))
    return cv2.resize(patch, (36, 36), interpolation=cv2.INTER_AREA)


def _photos_targets(directory: Path) -> list[PhotosTarget]:
    try:
        config = json.loads((directory / "photos-targets.json").read_bytes())
    except (OSError, ValueError):
        return []
    if (
        not isinstance(config, dict)
        or config.get("version") != 1
        or not isinstance(config.get("targets"), list)
    ):
        return []
    targets = []
    for row in config["targets"]:
        if not isinstance(row, dict):
            continue
        name = row.get("reference")
        center = row.get("center")
        if not isinstance(name, str) or not re.fullmatch(r"home-[\w.-]+\.jpg", name):
            continue
        if (
            not isinstance(center, list)
            or len(center) != 2
            or not all(type(v) in (int, float) and 0 < v < 1 for v in center)
        ):
            continue
        try:
            raw = (directory / name).read_bytes()
        except OSError:
            continue
        if not raw or hashlib.sha256(raw).hexdigest() != row.get("sha256"):
            continue
        layout = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        if layout is None:
            continue
        point = (float(center[0]), float(center[1]))
        icon = _icon_patch(layout, point)
        if icon is not None and cv2.cvtColor(icon, cv2.COLOR_BGR2GRAY).std() >= 10:
            targets.append(PhotosTarget(layout, point, icon))
    return targets


def _visible_target(frame, target: PhotosTarget) -> bool:
    if not matches_home(frame, target.layout):
        return False
    current = _icon_patch(frame, target.center)
    if current is None:
        return False
    # Ring colors and their placement distinguish the enrolled icon even
    # when a replacement icon leaves the rest of Home unchanged.
    score = cv2.matchTemplate(current, target.icon, cv2.TM_CCOEFF_NORMED).item()
    changed = cv2.absdiff(current, target.icon).max(axis=2) > 50
    return score >= 0.91 and changed.mean() < 0.12


def open_photos_fast(rig, capture, execute) -> dict:
    """Open native Photos once from an enrolled Home layout and verify it."""
    started = time.monotonic()
    moved = False

    def result(status, view=None):
        confirmed = time.monotonic_ns() if status == "done" else None
        report = _report("entity.open_photos", started, status, moved, view)
        if confirmed is not None:
            report["confirmed_monotonic_ns"] = confirmed
        return report

    directory = paths.calibration_dir() / "home-views"
    memory = load_shortcut_memory()
    targets = [] if memory else _photos_targets(directory)
    states = _app_states(directory, "app-fotos-")
    if not states:
        return result("unavailable")
    if not (rig.ready and rig.origin_pinned and rig.calibration.precision_verified):
        raise RuntimeError("Photos requires a ready, calibrated phone rig")

    def in_photos(frame):
        return frame is not None and any(_in_app(frame, state) for state in states)

    with rig.engaged(wait_seconds=TOOL_LOCK_WAIT_SECONDS):
        camera = rig.require_cam()
        before_gesture()
        rig.park()
        first = _fresh_frame(camera, capture)
        if in_photos(first):
            second = _fresh_frame(camera, capture)
            return result("done" if in_photos(second) else "unknown", second)
        if memory:
            from entity.common.bbox import center_of

            box = memory.icon_box("Photos")
            if box is None or not memory.matches(first):
                return result("unknown", first)
            second = _fresh_frame(camera, capture)
            if not memory.matches(second):
                return result("unknown", second)
            x, y = center_of(box)
            tap_box = list(box)
        else:
            if not targets:
                return result("unavailable")
            candidates = [t for t in targets if _visible_target(first, t)]
            if len({t.center for t in candidates}) != 1:
                return result("unknown", first)
            second = _fresh_frame(camera, capture)
            if not any(_visible_target(second, t) for t in candidates):
                return result("unknown", second)
            # Version 1 stores the center on the original camera crop. Keep its
            # template in that frame; only the guard and physical press use glass.
            transforms = rig.require_transforms()
            mapping, _ = screen_to_crop_affine(
                transforms.pct_to_cam, transforms.cam_size
            )
            x, y = cv2.invertAffineTransform(mapping) @ [*candidates[0].center, 1]
            tap_box = [x, y, x, y]
        if not (0 < x < 1 and 0 < y < 1):
            return result("unknown", second)
        if rig.require_assistive_touch().overlaps_at(x, y):
            return result("unknown", second)
        moved = True
        log.info(
            "entity.open_photos tap_start elapsed_ms=%d",
            round((time.monotonic() - started) * 1000),
        )
        after = None
        try:
            execute(Tap(tap_box))
            rig.park()
            deadline = time.monotonic() + 3
            previous_match = False
            while time.monotonic() < deadline:
                after = _fresh_frame(camera, capture)
                match = in_photos(after)
                if previous_match and match:
                    return result("done")
                previous_match = match
        except TaskStopped:
            raise
        except Exception:
            # The first strike may have landed before a transport/vision error.
            # Preserve the attempt so the caller cannot replay it on recovery.
            log.exception("Photos tap or verification failed")
        return result("unknown", after)
