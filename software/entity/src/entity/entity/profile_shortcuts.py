"""Open the task's Clipboard and ProfileGram shortcuts under one hardware lease."""

import logging
import time

import cv2
import numpy as np

from entity.common.bbox import center_of
from entity.core.orchestration.rig import TOOL_LOCK_WAIT_SECONDS
from entity.core.vision.preprocess import rectify_phone_crop
from entity.entity.execution_control import before_gesture
from entity.entity.home_shortcuts import HOME_ROWS, dark_tiles, nearby_tile
from entity.entity.profile_input_memory import load_profile_input
from entity.entity.shortcut_memory import load_shortcut_memory

log = logging.getLogger(__name__)


def _fresh_sample(camera, capture, *, after=0.0):
    if not camera.wait_frames(2, timeout=0.65):
        return None
    sample = capture()
    if sample.published_at > after and 0 <= time.time() - sample.published_at <= 2:
        return sample
    return None


def _home_sample(camera, capture, memory, *, after=0.0):
    sample = _fresh_sample(camera, capture, after=after)
    if sample and memory.matches(sample.frame):
        return sample.published_at
    return None


def _read_caption_cell(glass, reader, key, point):
    """Read just the enrolled label, stopping at the gap before either neighbor."""
    height, width = glass.shape[:2]
    x, y = point
    label_y = y + 0.052
    left, right = round(width * (x - 0.113)), round(width * (x + 0.113))
    top, bottom = round(height * (label_y - 0.021)), round(height * (label_y + 0.021))
    cell = glass[top:bottom, left:right]
    if not cell.size:
        return False
    words = reader.read(cell)
    if len(words) != 1:
        return False
    word = words[0]
    if word.confidence < 0.84 or "".join(word.text.casefold().split()) != key:
        return False
    center = center_of(word.bbox)
    return bool(
        center is not None
        and abs((left + center[0]) / width - x) <= 0.045
        and abs((top + center[1]) / height - label_y) <= 0.022
    )


def _home_captions(glass, points, reader):
    """Read all ten captions in their enrolled columns and confirm the full tile grid."""
    tiles = dark_tiles(glass)
    if len(tiles) != len(points) or not all(
        nearby_tile(tiles, pt) for pt in points.values()
    ):
        return False
    height, width = glass.shape[:2]
    expected = {
        "".join(name.casefold().split()): points[name]
        for row in HOME_ROWS[:-1]
        for name in row
        if name
    }
    seen = set()
    for word in reader.read(glass):
        key = "".join(word.text.casefold().split())
        if key not in expected:
            continue
        if key in seen or word.confidence < 0.84:
            return False
        center = center_of(word.bbox)
        if center is None:
            return False
        x, y = center
        tx, ty = expected[key]
        # Labels are under the icon, centered on its column. A pair of
        # neighboring or merged labels never independently verifies an icon.
        if abs(x / width - tx) > 0.045 or abs(y / height - (ty + 0.052)) > 0.022:
            return False
        seen.add(key)
    # Full-frame OCR may join neighboring captions or pick up a trailing
    # letter from the preceding column. Only a new exact reading in the
    # missing label's own cell can resolve it.
    return all(
        _read_caption_cell(glass, reader, key, point)
        for key, point in expected.items()
        if key not in seen
    )


def _scene_thumbnail(frame):
    return cv2.cvtColor(
        cv2.resize(frame, (80, 170), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY
    )


def _confirmed_home(camera, capture, memory, reader_factory):
    sample = _fresh_sample(camera, capture)
    if sample is None:
        return None
    if memory.matches(sample.frame):
        return sample.published_at
    if reader_factory is None or not memory.matches_structure(sample.frame):
        return None

    # An enrolled grid with exact captions can still identify Home when the
    # camera changes hue. A fresh matching frame rules out an intervening sheet.
    height, width = sample.frame.shape[:2]
    glass = rectify_phone_crop(sample.frame, memory.mapping, (width, height))
    try:
        if not _home_captions(glass, memory.points, reader_factory()):
            return None
    except (OSError, RuntimeError, ValueError, ImportError):
        log.warning("ProfileGram recovery could not read Home captions", exc_info=True)
        return None
    # OCR can take seconds on the Pi. Admit from fresh matching pixels after
    # recognition, even if the operator or iOS changed the screen mid-read.
    confirmed = _fresh_sample(camera, capture, after=sample.published_at)
    if confirmed is None or not 0 < confirmed.published_at - sample.published_at <= 20:
        return None
    if not memory.matches_structure(confirmed.frame):
        return None
    change = cv2.absdiff(
        _scene_thumbnail(sample.frame), _scene_thumbnail(confirmed.frame)
    )
    if np.quantile(change, 0.99) > 16:
        return None
    log.info(
        "ProfileGram verified Home from the enrolled grid and ten OCR captions"
    )
    return confirmed.published_at


def _stable_home(camera, capture, memory, changed, fetched_at):
    # Inspect from the lifted Clipboard position. Allow the shortcut overlay
    # to finish. A repeated buffered image cannot prove Home is stable.
    deadline = time.monotonic() + 2.4
    first = None
    while time.monotonic() < deadline and not changed():
        try:
            seen = _home_sample(camera, capture, memory, after=fetched_at)
        except (OSError, RuntimeError):
            # No ProfileGram contact has occurred; the caller can inspect from park.
            return None
        if seen is None:
            first = None
        elif first is None:
            first = seen
        elif seen - first >= 0.3:
            return seen
        time.sleep(0.08)
    return None


def _enter_saved_username(press, profile, memory, control):
    # Wait for iOS to dismiss Clipboard, present the prompt, display Paste,
    # and apply the paste. Travel time to the next control is additional.
    steps = (
        (1.2, center_of(profile), "home_shortcut_tap"),
        (1.3, memory.points["field"], "long_press"),
        (0.45, memory.points["paste"], "tap"),
        (0.35, memory.points["done"], "tap"),
    )
    for settle, (x, y), gesture in steps:
        time.sleep(settle)
        if control.done():
            return {"status": "interrupted", "moved": True}
        before_gesture()
        if control.done():
            return {"status": "interrupted", "moved": True}
        press([x, y, x, y], gesture)
    return {"status": "submitted", "moved": True, "revision": memory.revision}


def open_profile_shortcuts(
    rig, capture, press, tasks, username, resume_ticket=None, *, ocr_reader=None,
    replay_prompt=False,
):
    if resume_ticket is None:
        owner = tasks.profile_shortcuts_control(username)
        if owner is None:
            return {"status": "task_mismatch", "moved": False}
        task_id, control = owner
    else:
        task_id = tasks.shortcut_task_id()

    with rig.locked(wait_seconds=TOOL_LOCK_WAIT_SECONDS):
        if not (rig.ready and rig.origin_pinned and rig.calibration.precision_verified):
            return {"status": "unavailable", "moved": False}
        memory = load_shortcut_memory()
        if not memory:
            return {"status": "unavailable", "moved": False}
        clipboard, profile = (
            memory.icon_box("Clipboard"),
            memory.icon_box("ProfileGram"),
        )
        if not clipboard or not profile:
            return {"status": "unavailable", "moved": False}
        assistive = rig.require_assistive_touch()
        if any(assistive.overlaps_at(*center_of(box)) for box in (clipboard, profile)):
            return {"status": "occluded", "moved": False}
        prompt = None
        if replay_prompt:
            prompt = load_profile_input()
            if prompt is None:
                return {"status": "unavailable", "moved": False}
            if any(assistive.overlaps_at(*point) for point in prompt.points.values()):
                return {"status": "occluded", "moved": False}

        camera = rig.require_cam()
        bridge = rig.require_bridge()
        if resume_ticket is not None and not bridge.claim_profile_remainder(
            task_id, resume_ticket, username, consume=False
        ):
            return {"status": "expired", "moved": False}
        initial = _confirmed_home(camera, capture, memory, ocr_reader)
        if initial is None:
            return {"status": "wrong_page", "moved": False}
        before_gesture()
        if not 0 <= time.time() - initial <= 2:
            return {"status": "wrong_page", "moved": False}
        if resume_ticket is not None:
            if not bridge.claim_profile_remainder(task_id, resume_ticket, username):
                return {"status": "expired", "moved": False}
            try:
                rig.begin_motion_locked()
                try:
                    press(list(profile), "home_shortcut_tap")
                finally:
                    rig.park()
            except (RuntimeError, OSError, ValueError):
                log.exception("ProfileGram contact after park could not be confirmed")
                return {"status": "uncertain", "moved": True}
            return {"status": "opened", "moved": True}

        def read_term():
            if (
                not control.done()
                and tasks.shortcut_clipboard_term(task_id) == username
            ):
                return username
            return None

        if not read_term() or not tasks.profile_shortcuts_control(
            username, reserve=control
        ):
            return {"status": "task_mismatch", "moved": False}

        can_resume = False
        ticket = bridge.prepare_shortcut_text(task_id, read_term, fresh=True)
        try:
            if control.done() or not 0 <= time.time() - initial <= 2:
                return {"status": "interrupted", "moved": False}
            rig.begin_motion_locked()
            try:
                press(list(clipboard), "home_shortcut_tap")
                deadline = time.monotonic() + 12
                while time.monotonic() < deadline and not control.done():
                    receipt = bridge.shortcut_text_receipt(task_id, ticket)
                    if receipt != "pending":
                        break
                    time.sleep(0.12)
                else:
                    receipt = None
                if control.done() or receipt != "fetched":
                    return {"status": "clipboard_unconfirmed", "moved": True}

                if prompt is not None:
                    return _enter_saved_username(press, profile, prompt, control)

                seen = _stable_home(camera, capture, memory, control.done, time.time())
                if control.done():
                    return {"status": "interrupted", "moved": True}
                if seen is not None:
                    before_gesture()
                    if control.done():
                        return {"status": "interrupted", "moved": True}
                    if 0 <= time.time() - seen <= 2:
                        press(list(profile), "home_shortcut_tap")
                        return {"status": "opened", "moved": True}
                # No ProfileGram contact occurred. Once parked, the caller can
                # verify Home without the carriage and continue with this GET.
                can_resume = True
                return {"status": "clipboard_ready", "moved": True, "ticket": ticket}
            finally:
                rig.park()
        except (RuntimeError, OSError, ValueError):
            # Controller errors can follow either contact or the final park.
            can_resume = False
            log.exception("Clipboard/ProfileGram contact could not be confirmed")
            return {"status": "uncertain", "moved": True}
        finally:
            bridge.close_shortcut_text(task_id, ticket, profile_remaining=can_resume)
