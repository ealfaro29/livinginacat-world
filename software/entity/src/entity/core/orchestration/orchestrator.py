"""
Entity orchestrator — the agent's action surface.

A thin facade that composes the two orchestration halves and keeps only
the tool operations the MCP layer exposes:

- ``rig`` (:class:`HardwareRig`) — devices, calibration, the busy lock,
  lifecycle, and primitive positioning moves;
- ``perception`` (:class:`Perception`) — detectors, frame acquisition,
  the watchdog, and the exposure tune.

Everything gesture-shaped funnels through the single validated dispatch
(``_execute``) under the single lock + observation bracket
(``_observed``). Consumers that don't gesture (calibration and
hardware-setup handlers) take the rig directly and never see this
surface. Image processing lives in entity.core.vision — the
orchestrator never touches pixels.
"""

import logging
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, assert_never, cast

if TYPE_CHECKING:
    import numpy as np

from entity.common.gesture_vocab import STEP_ARG, STEP_TOOL
from entity.core.hardware.frame_reader import PublishedFrame
from entity.core.orchestration import gestures, unlock
from entity.core.orchestration.clipboard import (
    ClipboardSyncError,
    ClipboardSyncState,
)
from entity.core.orchestration.observation import (
    GestureObserver,
    GestureResult,
    ViewResult,
)
from entity.core.orchestration.perception import Perception
from entity.core.orchestration.rig import TOOL_LOCK_WAIT_SECONDS, HardwareRig
from entity.core.vision.util import (
    decode_image,
    encode_view_jpeg,
    validate_bbox,
)
from entity.entity.camera_activity import observe
from entity.entity.execution_control import before_gesture
from entity.entity.readiness import can_run_tasks

log = logging.getLogger(__name__)


class Entity:
    """Facade over the rig + perception: the tool operations MCP exposes."""

    def __init__(self):
        self.rig = HardwareRig()
        self.perception = Perception(self.rig)
        # Accessor lambdas, not the objects: both are replaced after
        # construction (calibration, tests), and the validator must see
        # the current ones.
        self._validator = gestures.GestureValidator(
            assistive_touch=lambda: self.rig.assistive_touch,
            transforms=lambda: self.rig.require_transforms(),
        )
        self._clipboard = ClipboardSyncState()
        # Long-lived so the located "1" bbox caches across unlocks.
        self._unlock = unlock.PhoneUnlock()
        # Lambdas, not bound methods: they look `grab`/`detect` up on the
        # perception object at call time, so a replaced (or test-patched)
        # implementation is honored for the observer too.
        self._observer = GestureObserver(
            park=self.rig.park,
            grab=lambda: self.perception.glass_snapshot(),
            detect=lambda frame: self.perception.detect(frame),
            on_quality=lambda report, streak: self.perception.on_quality_report(
                report, streak
            ),
            # Synchronous: grab paths run inside rig.engaged(), so the
            # inline fix must not re-acquire — tune_now assumes the lock.
            fix_exposure=lambda: self.perception.tune_now(),
            needs_fix=lambda report: self.perception.needs_inline_fix(report),
        )

    # ─── Lifecycle ─────────────────────────────────────────────

    def become_ready(self, *, park_for_camera: bool = True) -> bool:
        """Settle the camera (exposure tune), THEN flip the
        ready flag under the same rig lock. A reconnect cannot swap the
        camera between tuning and marking it ready. Duplicate requests
        wait for the first tune and then no-op; the rig lock supplies
        both device ownership and single-flight behavior.

        A failed park/tune is fail-open, but a busy or closed rig is not
        marked ready. Wait as long as a tool operation before skipping.
        Return whether readiness was confirmed.
        Callers: warm-start, /api/ready."""
        if self.rig.ready:
            return True
        try:
            with self.rig.locked(wait_seconds=TOOL_LOCK_WAIT_SECONDS):
                if self.rig.ready:
                    return True
                self.settle_camera_locked(park_for_camera=park_for_camera)
                self.rig.mark_ready()
                return self.rig.ready
        except RuntimeError as exc:
            log.info("ready setup skipped: %s", exc)
            return False

    def settle_camera_locked(self, *, park_for_camera: bool) -> None:
        """Settle the verified session before publishing readiness under the same rig lock."""
        self.rig.assert_locked()
        # A reconnect invalidates the arm's work frame. Settling the
        # camera cannot make gestures safe until it has been re-pinned.
        self.rig.require_hardware()
        try:
            if park_for_camera:
                self.rig.park()
            self.perception.tune_now()
        except Exception:
            log.exception(
                "camera settle failed — continuing readiness",
                extra={
                    "console_message": "Camera adjustment failed — continuing with current settings"
                },
            )

    def shutdown(self):
        """Release the coil, park, and close every device handle.
        Kept on the facade so teardown callers (`server/app.py`, atexit)
        hold one object; the work is `HardwareRig.shutdown`."""
        self.rig.shutdown()

    # ─── Screen views ─────────────────────────────────────────

    def peek(self) -> ViewResult:
        """Overhead camera snapshot + icon detection + OCR.

        A blurry or blown first frame waits 2s and re-grabs once; a
        persistently blown one — or the first bright reference after a
        deferred cold-start tune — gets an inline exposure re-tune
        before the view ships (``GestureObserver.peek_frame`` owns that
        acquisition policy).

        Returns an annotated JPEG, the matching element listing, the frame's
        host publication time and a separate camera notice. MCP keeps the
        image/listing adjacent and carries the time as metadata.
        """
        with self.rig.engaged(wait_seconds=TOOL_LOCK_WAIT_SECONDS):
            grab = self._observer.peek_frame()
            listing, annotated = self.perception.detect(grab.frame)
            warning = self._observer.observe_quality(
                "peek", grab.report, retuned=grab.retuned
            )
            # detect() types the annotated frame as `object`; it is always
            # the bbox-drawn ndarray from detect_ui_elements.
            return ViewResult(
                jpeg=encode_view_jpeg(cast("np.ndarray", annotated)),
                listing=listing,
                observed_after=grab.observed_after,
                warning=warning,
            )

    def screenshot(self) -> tuple[bytes, str]:
        """Pixel-perfect phone screenshot + icon detection + OCR.

        Returns an annotated JPEG (icon bboxes drawn) and the matching
        element listing — same shape as peek(), but sourced from the
        phone's own screenshot instead of the camera.
        """
        with self.rig.engaged(wait_seconds=TOOL_LOCK_WAIT_SECONDS):
            before_gesture()
            data = self.rig.take_screenshot()
            if data is None:
                hint = self.rig.require_bridge().connectivity_hint()
                raise TimeoutError(
                    f"Screenshot upload timed out — {hint or 'check the iOS Shortcut'}"
                )

            received = time.time()
            frame = decode_image(data)
            observe(PublishedFrame(frame, received))
            # Detection runs on the native-resolution screenshot;
            # encode_view_jpeg caps the image the agent sees.
            listing, annotated = self.perception.detect(frame)
            # detect() types the annotated frame as `object`; it is always
            # the bbox-drawn ndarray from detect_ui_elements.
            return encode_view_jpeg(cast("np.ndarray", annotated)), listing

    # ─── Gesture primitives ────────────────────────────────────

    def _press(self, bbox: list[float], gesture: str):
        """Shared body of the press gestures: AT guard, move to the bbox
        center, fire the arm method named `gesture`, wait idle. The
        gesture vocabulary and StylusArm deliberately share the names
        `tap` / `double_tap` / `long_press`. Caller must hold the lock."""
        self._validator.require_no_at_overlap(bbox, gesture)
        self.rig.move_to_bbox_center(bbox)
        arm = self.rig.require_arm()
        getattr(arm, gesture)()
        arm.wait_idle()

    def _swipe(
        self,
        bbox: list[float],
        direction: gestures.Direction,
        size: gestures.Size = "m",
        speed: gestures.Speed = "medium",
        start_dwell: float = 0.0,
        end_dwell: float = 0.0,
        home_page: bool = False,
    ):
        """Swipe from bbox center: AT-crossing guard, then the rig's swipe
        primitive — resolving the size keyword to a screen-fraction
        distance is the facade's only geometry job here. `start_dwell` /
        `end_dwell` (s) anchor the touch-down / hold the endpoint (see
        arm.swipe_to). Caller must hold the lock."""
        self._validator.require_no_at_crossing(bbox, direction, size)
        self.rig.swipe_from_bbox(
            bbox,
            direction,
            gestures.SWIPE_DISTANCES[size],
            speed,
            start_dwell=start_dwell,
            end_dwell=end_dwell,
            home_page=home_page,
        )

    # ─── Screen-change verdict ────────────────────────────────

    def _observed(self, act) -> "GestureResult":
        """Lock, run `act` (which returns its action text) bracketed by
        the observer's verdict/view frames — the single lock +
        observation bracket every mutating tool goes through."""
        with self.rig.engaged(wait_seconds=TOOL_LOCK_WAIT_SECONDS):
            return self._observer.with_view(act)

    def _execute(self, step: gestures.Gesture) -> str:
        """Run one typed, already-validated gesture and compose its
        action text — the single dispatch point shared by the public
        gesture methods, `sequence` steps, and the macro recipes.
        Caller must hold the lock."""
        self.rig.assert_locked()
        before_gesture()
        return self._execute_admitted(step)

    def _execute_admitted(self, step: gestures.Gesture) -> str:
        """Caller holds the rig lock and has admitted this contact at its last visual check."""
        match step:
            case gestures.Tap(bbox):
                self._press(bbox, "tap")
                return f"Tapped at bbox {bbox}"
            case gestures.DoubleTap(bbox):
                self._press(bbox, "double_tap")
                return f"Double tapped at bbox {bbox}"
            case gestures.LongPress(bbox):
                self._press(bbox, "long_press")
                return f"Long pressed at bbox {bbox}"
            case gestures.Swipe(bbox, direction, size, speed, start_dwell, end_dwell, home_page):
                self._swipe(bbox, direction, size, speed, start_dwell, end_dwell, home_page)
                return f"Swiped {direction} {size} at bbox {bbox}"
            case gestures.SendToClipboard(text):
                return self._send_to_clipboard(text)
            case _:
                assert_never(step)

    def _run_gesture(self, step: gestures.Gesture) -> "GestureResult":
        """Run one typed gesture under the observation bracket."""
        return self._observed(lambda: self._execute(step))

    def _run_macro(
        self, steps: tuple[gestures.Gesture, ...], result: str
    ) -> "GestureResult":
        """Lock, replay a recipe's steps through the shared dispatch
        bracketed by verdict/view frames, and return the fixed `result`
        text fused with the post-gesture view — the shared shape of the
        macro gestures (home_screen / go_back / force_quit)."""

        def act() -> str:
            for step in steps:
                self._execute(step)
            return result

        return self._observed(act)

    # ─── Public gestures (with lock) ─────────────────────────

    def tap(self, bbox: list[float]) -> "GestureResult":
        """Single tap at the center of a bbox."""
        validate_bbox(bbox)
        return self._run_gesture(gestures.Tap(bbox))

    def double_tap(self, bbox: list[float]) -> "GestureResult":
        """Double tap at the center of a bbox."""
        validate_bbox(bbox)
        return self._run_gesture(gestures.DoubleTap(bbox))

    def long_press(self, bbox: list[float]) -> "GestureResult":
        """Long press (~1.2s) at the center of a bbox."""
        validate_bbox(bbox)
        return self._run_gesture(gestures.LongPress(bbox))

    def swipe(
        self,
        bbox: list[float],
        direction: gestures.Direction,
        size: gestures.Size = "m",
        speed: gestures.Speed = "medium",
        *,
        home_page: bool = False,
    ) -> "GestureResult":
        """Swipe from the bbox center in `direction` by `size` screen fraction.

        `no visible change` in the verdict after a scroll swipe = end of
        the list."""
        self._validator.validate_swipe(bbox, direction, size, speed)
        if home_page and (
            (direction, size, speed) != ("left", "xl", "fast")
            or tuple(bbox) not in gestures.HOME_PAGE_LANES
        ):
            raise ValueError("Home paging requires the enrolled leftward swipe lane.")
        return self._run_gesture(gestures.Swipe(bbox, direction, size, speed, home_page=home_page))

    def _send_to_clipboard(self, text: str) -> str:
        """Copy text via AssistiveTouch long-press. Caller must hold the lock.

        Raises ``ClipboardSyncError`` when the phone never fetches the
        text — the phone's clipboard still holds the PREVIOUS content,
        so any follow-up paste would insert stale text. Raising (not
        returning) makes a ``sequence`` abort before its paste/send
        steps; the standalone tool surfaces it as a tool error.

        The messages deliberately do NOT echo `text`: the agent already
        sees it in its own tool_call args, and inside a `sequence` this
        string joins the action text the engine scans for the screen
        verdict — echoed free-form content (often quoted from an IM or
        the screen) could carry marker-like text (`entity.common.verdict`)."""
        # Require BEFORE queueing: text queued and then raised on a missing
        # AT setup would sit on the bridge for a late Shortcut run to fetch.
        self.rig.require_assistive_touch()
        timeout = self._clipboard.begin()
        # The queue/long-press/wait/un-queue choreography is the rig's
        # (`sync_clipboard`); the facade owns only the retry/miss policy.
        if self.rig.sync_clipboard(text, timeout):
            self._clipboard.confirm()
            return f"Copied {len(text)} chars to phone clipboard"
        raise ClipboardSyncError(
            self._clipboard.record_miss(self.rig.require_bridge().connectivity_hint())
        )

    def send_to_clipboard(self, text: str) -> str:
        """Copy text to the phone's clipboard via AssistiveTouch long-press."""
        with self.rig.engaged(wait_seconds=TOOL_LOCK_WAIT_SECONDS):
            before_gesture()
            return self._send_to_clipboard(text)

    def _run_step(self, tool: str, arg) -> str:
        """Dispatch one sequence step. Caller must hold the lock.

        `parse_step` resolves the string-keyed arg into a typed gesture
        (raising the agent-facing ValueError on bad shape/range);
        `_execute` runs it — the same executor the public gesture
        methods use.
        """
        return self._execute(self._validator.parse_step(tool, arg))

    def sequence(self, steps: list[dict]) -> "GestureResult":
        """Run multiple gestures atomically — one lock held across all steps.

        Each step: {"tool_name": str, "arg": ...}. Stops on first failure.
        Lock is acquired once; no park between steps. Per-step camera
        checks are deliberately absent: the stylus occludes the screen
        mid-batch, and the sanctioned fast paths (paste popovers) EXPECT
        the screen to change between steps — so safety comes from the
        grounding policy (CONVENTION § Sequence bundling) plus the
        whole-batch verdict and fused final view returned here.
        """

        def act() -> str:
            lines = []
            for i, s in enumerate(steps, 1):
                # Keep malformed steps inside the try so prior results survive.
                # The failure parser requires a single-token tool label.
                label = "?"
                try:
                    tool = s[STEP_TOOL]
                    if isinstance(tool, str) and tool.isidentifier():
                        label = tool
                    result = self._run_step(tool, s.get(STEP_ARG))
                    lines.append(f"{i} {label} ok — {result}")
                except Exception as e:
                    lines.append(f"{i} {label} FAIL ({e})")
                    break
            return "\n".join(lines)

        return self._observed(act)

    # ─── Macro gestures (iOS recipes in gestures.py) ─────────

    def home_screen(self) -> "GestureResult":
        """Go to the home screen via bottom-edge swipe up."""
        return self._run_macro(gestures.HOME_SCREEN, "Went to home screen")

    def entity_home_fast(self, *, observe_only: bool = False) -> dict:
        from entity.entity.home import return_home

        return return_home(
            self.rig,
            self.perception.cropped_snapshot,
            self._execute,
            observe_only=observe_only, admitted_execute=self._execute_admitted,
            capture_glass=self.perception.glass_snapshot,
        )

    def entity_tap_home_shortcut(self, label: str) -> dict:
        from entity.entity.home import tap_home_shortcut

        return tap_home_shortcut(
            self.rig, self.perception.cropped_snapshot, self._press, label
        )

    def entity_open_profile_shortcuts(
        self, tasks, username: str, ticket: str | None = None, *, replay_prompt: bool = False
    ) -> dict:
        from entity.entity.profile_shortcuts import open_profile_shortcuts

        return open_profile_shortcuts(
            self.rig, self.perception.cropped_snapshot, self._press, tasks, username, ticket,
            ocr_reader=self.perception.ocr_reader, replay_prompt=replay_prompt,
        )

    def entity_replay_profilegram(self, tasks, username: str):
        report = self.entity_open_profile_shortcuts(tasks, username, replay_prompt=True)
        if report["status"] != "submitted":
            return report, None
        # The sequence cleared the lens after Done. This is a read-only lease.
        # The image and listing must come from the same post-action camera frame.
        try:
            with self.rig.locked(wait_seconds=TOOL_LOCK_WAIT_SECONDS):
                camera = self.rig.require_cam()
                if not camera.wait_frames(2, timeout=1.2):
                    return report, None
                grab = self._observer.peek_frame(already_parked=True)
                listing, frame = self.perception.profile_text(grab.frame, rectified=True)
                view = ViewResult(
                    jpeg=encode_view_jpeg(frame), listing=listing,
                    observed_after=grab.observed_after,
                    warning=self._observer.observe_quality("peek", grab.report, retuned=grab.retuned),
                )
        except (RuntimeError, OSError, ValueError, ImportError):
            log.warning("ProfileGram final observation unavailable", exc_info=True)
            return report, None
        return report, view

    def entity_replay_instagram_post(
        self,
        revision: str,
        home_observed_after: float,
        control_changed: Callable[[], bool],
    ) -> dict:
        """Long-press the enrolled Dock icon and tap the enrolled menu item under one lease."""
        from entity.entity.action_memory import INSTAGRAM_NEW_POST, load_action

        def press_point(point, gesture):
            # The existing tool primitive accepts a region and drives its exact centre.
            x, y = point
            self._press([x - 0.001, y - 0.001, x + 0.001, y + 0.001], gesture)

        with self.rig.locked(wait_seconds=TOOL_LOCK_WAIT_SECONDS):
            if not (can_run_tasks(self.rig) and self.rig.origin_pinned):
                return {"status": "unavailable", "moved": False}
            memory = load_action(INSTAGRAM_NEW_POST)
            if memory is None or memory.revision != revision:
                return {"status": "unavailable", "moved": False}
            dock = memory.points["instagram_dock"]
            menu = memory.points["new_post"]
            assistive_touch = self.rig.require_assistive_touch()
            if assistive_touch.overlaps_at(*dock) or assistive_touch.overlaps_at(*menu):
                return {"status": "unavailable", "moved": False}

            before_gesture()
            if control_changed() or not 0 <= time.time() - home_observed_after <= 45:
                return {"status": "unavailable", "moved": False}
            self.rig.begin_motion_locked()
            try:
                try:
                    press_point(dock, "long_press")
                    released_at = time.monotonic()
                    time.sleep(0.35)  # Allow the iOS quick-actions menu to settle.
                    before_gesture()
                    if control_changed() or time.monotonic() - released_at > 3.0:
                        return {"status": "uncertain", "moved": True}
                    press_point(menu, "tap")
                finally:
                    self.rig.park()
            except (RuntimeError, OSError, ValueError):
                # A controller error can arrive after contact, including during park.
                log.exception("Instagram New post gesture could not be confirmed")
                return {"status": "uncertain", "moved": True}
            return {"status": "executed", "moved": True}

    def entity_open_photos_fast(self) -> dict:
        from entity.entity.home import open_photos_fast

        return open_photos_fast(
            self.rig, self.perception.cropped_snapshot, self._execute
        )

    def go_back(self) -> "GestureResult":
        """Go back one screen via left-edge swipe right.

        `no visible change` in the verdict = the edge swipe didn't pop
        (modal, root tab, image viewer) — the cue to try another exit."""
        return self._run_macro(gestures.GO_BACK, "Went back")

    def force_quit(self) -> "GestureResult":
        """Force-quit current app via the iOS app-switcher recipe
        (gestures.FORCE_QUIT): open with swipe-up-and-hold, drag the
        clipped current-app card to center, fling it, dismiss the
        switcher. The attached view shows where you landed."""
        return self._run_macro(gestures.FORCE_QUIT, "Force-quit current app")

    def unlock_phone(self) -> "GestureResult":
        """Unlock the phone with passcode 111111 — wake, swipe up, find the
        keypad "1", tap it six times.

        Fully mechanical (no AI) with a dedicated throwaway passcode. The
        imperative timing dance (Face-ID wait, keypad OCR poll, stale-keypad
        re-arm) lives in ``unlock.PhoneUnlock``, which caches the located
        "1" so later unlocks skip OCR; the facade only supplies the lock +
        observation bracket and the two collaborators it needs. Single-shot
        on purpose: no pixel verify — the attached view shows whether the
        phone unlocked, and the AGENT retries if not.
        """
        return self._observed(
            lambda: self._unlock.unlock_phone(
                self._execute, self.perception, self.rig.park
            )
        )
