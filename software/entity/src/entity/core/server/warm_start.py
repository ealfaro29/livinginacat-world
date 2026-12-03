"""Warm-start: resume from the saved Calibration bundle.

``try_resume`` (called only when ``entity server --warm-start`` or
``--hot-start`` is passed) loads the bundle from disk into
``rig.calibration``, reconnects hardware, runs an end-to-end sanity tap,
and flips the ready flag only if every test passes. ``--hot-start``
(``verify=False``) is the same resume minus every step that touches the
phone: no bridge wait, no sanity tap, no home-screen swipe — the user
vouches that nothing moved. A plain ``entity server`` boot ignores
the bundle entirely — see ``core/server/app.py``.

On clean shutdown the arm parks at the reference spot (``PARK_PCT``).
Between gestures it can use a closer corner. An interrupted excursion
requires manual positioning. On clean reconnect the tip is at the reference, not at
the calibrated origin. ``arm.setup()``'s ``G92 X0 Y0`` would wrongly
declare the park spot to be ``(0, 0)`` and shift the whole frame, so
``restore_park_origin`` re-pins the origin from the park coordinate to
keep ``pct_to_grbl`` valid. The sanity tap is the only mechanism that
catches violations of this invariant (crash mid-move, power cut, arm
bumped — anything that leaves the tip somewhere other than the park
spot). Under ``--hot-start`` nothing catches them: the first symptom of
a violated invariant is a gesture landing off-target.
"""

import logging
import os
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING, cast

from entity.common.config import CONFIG
from entity.core.hardware.device import DeviceNotFound

# Re-exported from core.server.net (its true home) so existing callers —
# `warm_start.wait_for_port`, `from ...warm_start import wait_for_port` —
# keep working. The redundant alias marks it an intentional re-export.
from entity.core.server.net import wait_for_port as wait_for_port

if TYPE_CHECKING:
    from entity.core.bridge import CalibrationState, PageState
    from entity.core.calibration import ViewportShift
    from entity.core.orchestration import Entity

log = logging.getLogger(__name__)


def _resume_camera_index(override: int | None, saved: int | None) -> int:
    if override is not None:
        return override
    device = os.environ.get("ENTITY_CAMERA_DEVICE")
    if not device:
        return saved if saved is not None else 0
    link = Path(device)
    try:
        if link.parent == Path("/dev/v4l/by-id") and link.name.endswith(
            "-video-index0"
        ):
            target = link.resolve(strict=True)
            if target.parent == Path("/dev") and (
                match := re.fullmatch(r"video(\d+)", target.name)
            ):
                return int(match[1])
    except OSError as exc:
        raise DeviceNotFound("The configured USB camera is unavailable") from exc
    raise DeviceNotFound("The configured USB camera is not a capture device")


def resume_flag(verify: bool) -> str:
    """User-facing CLI flag for a resume mode — the single source of the
    verify → ``--warm-start`` / ``--hot-start`` mapping, shared with
    ``cli/server.py``'s log messages."""
    return "--warm-start" if verify else "--hot-start"


# How long to wait for the phone to (re)load /bridge, in seconds.
BRIDGE_WAIT_TIMEOUT = CONFIG.warm_start.bridge_wait_timeout_seconds
# After a /bridge load is detected, let the page finish rendering before
# we start tapping dots at it.
BRIDGE_SETTLE_SECONDS = CONFIG.warm_start.bridge_settle_seconds


def _sanity(
    controller: "Entity", calib: "CalibrationState", phone: "PageState"
) -> bool:
    """Run a compact end-to-end tap verification. Returns True iff every
    tap landed within tolerance. No-touches counts as failure — warm-start
    only succeeds when we've proven the calibration still holds.

    On failure, logs the specific diagnosis (no touches = /bridge not open;
    touches but off = arm/phone/camera moved) so the caller can stay terse.
    """
    from entity.core.calibration.calibrate import validate_calibration

    rig = controller.rig
    cal = rig.calibration
    pct_to_grbl, pct_to_cam, cam_size = cal.pct_to_grbl, cal.pct_to_cam, cal.cam_size
    if pct_to_grbl is None or pct_to_cam is None or cam_size is None:
        # try_resume gates on `loaded.complete` before calling — reaching
        # here with a partial bundle is a programming error.
        raise RuntimeError("_sanity called without a complete calibration bundle")
    phone.set_mode("calibrate")
    try:
        rig.begin_motion_locked()
        results = validate_calibration(
            rig.require_arm(),
            rig.require_cam(),
            calib,
            cal.effective_rotation(),
            pct_to_grbl,
            pct_to_cam,
            cam_size=cam_size,
            num_tests=2,
            park=lambda: rig.park(nearest=False),
        )
        if any(r.get("reference_lost") for r in results):
            rig.calibration.precision_verified = False
            rig.begin_reference_probe()
            log.error(
                "--warm-start: arm position differs from the reported touch; recover the work frame"
            )
            return False
    except BaseException:
        rig.calibration.precision_verified = False
        rig.begin_reference_probe()
        raise
    finally:
        phone.set_mode("bridge")

    total = len(results)
    received = sum(1 for r in results if r.get("error", 999) < 999)
    passed = sum(1 for r in results if r["passed"])
    if passed == total:
        log.info(f"--warm-start: sanity passed ({passed}/{total} taps)")
        return True
    if received == 0:
        log.error(
            "--warm-start: sanity — no taps registered. "
            "Is the phone's /bridge page open and foregrounded?"
        )
    else:
        log.error(
            f"--warm-start: sanity — {passed}/{total} taps within tolerance "
            f"({received}/{total} touches received). Calibration looks stale "
            f"(arm, phone, or camera likely moved since last setup).",
            extra={
                "console_message": f"Calibration check failed ({passed}/{total} taps) — run `entity setup hardware`"
            },
        )
    return False


def try_resume(
    cam_index_override: int | None,
    *,
    verify: bool = True,
    clean_restart: bool = False,
    controller: "Entity",
    calib: "CalibrationState",
    phone: "PageState",
) -> bool:
    """Connect hardware, run sanity, flip ready if everything holds.

    Camera index comes from ``--cam-index`` if provided, else from
    ``bundle.cam_index``, else 0.

    ``verify=False`` (``--hot-start``) trusts the resting-position
    invariant outright: the bridge wait, the sanity tap, and the final
    home-screen swipe are all skipped, so the phone is never touched and
    the server is ready as soon as hardware reconnects.

    The assembled state objects come in as parameters (the caller,
    ``cli/server.py``, passes the default assembly's) — no back-import
    into ``core.server.app``, so this runs against fakes in tests.

    Returns True on success; False (with a logged reason) if the bundle
    is incomplete, hardware reconnect fails, or sanity doesn't pass.
    The caller exits non-zero so the user can fall back to plain
    ``uv run entity`` + ``setup.py``.
    """
    from entity.core.calibration.state import BUNDLE_PATH, Calibration

    if clean_restart:
        verify = False
    flag = "managed restart" if clean_restart else resume_flag(verify)
    rig = controller.rig
    loaded = Calibration.load()
    if loaded is None:
        if BUNDLE_PATH.exists():
            # The file is there but didn't parse (corrupt, or an
            # incompatible schema version) — a different fix than
            # "run setup for the first time".
            log.error(
                f"{flag}: calibration bundle on disk is unreadable or "
                "incompatible — recalibrate with `entity setup hardware`"
            )
        else:
            log.error(
                f"{flag}: no calibration bundle on disk",
                extra={
                    "console_message": "No saved calibration — run `entity setup hardware`"
                },
            )
        return False
    log.info(
        f"{flag}: loaded bundle (rotation={loaded.cam_rotation}, "
        f"complete={loaded.complete})",
        extra={
            "event": "calibration.restoring",
            "console": True,
            "console_message": "Checking saved calibration"
            if verify
            else "Using saved calibration",
        },
    )
    if not loaded.complete:
        # Gate BEFORE any state lands in the session: an incomplete
        # bundle must not leak a stale viewport shift / screen dimension
        # into the live calib state the interactive wizard then runs
        # against.
        log.error(
            f"{flag}: bundle on disk is incomplete",
            extra={
                "console_message": "Saved calibration is incomplete — run `entity setup hardware`"
            },
        )
        return False
    cal = loaded
    # Hold the hardware lock from BEFORE the reconnect: connect_arm /
    # connect_camera flip `hardware_ready` the moment they succeed, and the
    # MCP plane is already serving — an unlocked gap between connect and
    # restore_park_origin would let a concurrent tool call pass
    # require_hardware() and drive (or auto-park) the arm in the mis-pinned
    # G92 frame arm.setup() just declared (physically displacing the tip),
    # or grab the lock first so the resume's own non-blocking acquire aborts
    # with "busy". Acquiring up front makes the invariant structural: tools
    # can never observe hardware_ready with the lock free until the origin
    # is re-pinned; racing callers fail fast with the busy error instead.
    # (rig.engaged() can't be used here — its require_hardware() gate would
    # reject the not-yet-connected rig. rig.locked() is the same lock bracket
    # without that gate; the auto-park below is this path's own.)
    with rig.locked():
        if clean_restart:
            rig.begin_managed_restart()
        # Installing saved geometry also needs the lock: a concurrent gesture
        # must not start with one mapping and finish with another, and a busy
        # resume must leave the live session untouched.
        rig.calibration = cal
        shift = cast("ViewportShift", cal.viewport_shift)
        # A connected page reports its live dimensions when the host lacks them.
        # The bundle holds the expected geometry for comparison with that report.
        with calib.lock:
            calib.viewport_shift = shift
        if cal.precision_verified or verify:
            rig.assistive_touch.compute_at_screen_pos(shift)
        park_after_resume = verify
        try:
            try:
                if clean_restart:
                    rig.connect_arm(clean_restart=True)
                else:
                    rig.connect_arm()
                cam_index = _resume_camera_index(cam_index_override, cal.cam_index)
                rig.connect_camera(cam_index)
            except Exception as e:
                log.error(
                    f"{flag}: hardware reconnect failed: {e}",
                    exc_info=True,
                    extra={
                        "console_message": "Hardware could not reconnect — check arm and camera USB connections"
                    },
                )
                return False

            # The camera may have negotiated a different resolution than the
            # bundle was calibrated at (e.g. the [camera] config changed, or the
            # default moved). Same aspect → the 0-1 mapping holds, adopt the live
            # pixel size; different aspect → the mapping is broken, recalibrate.
            cam = rig.cam
            if cam is None:  # connect_camera above succeeded, so the handle is set
                raise RuntimeError(f"{flag}: camera missing after connect")
            live = cam.peek()
            if live is None:
                log.error(
                    f"{flag}: camera produced no frame",
                    extra={
                        "console_message": "Camera returned no image — check USB and power, then restart Entity"
                    },
                )
                return False
            live_h, live_w = live.shape[:2]
            if not cal.reconcile_cam_size((live_w, live_h)):
                log.error(
                    f"{flag}: capture aspect ratio changed since calibration "
                    "— run `entity` setup again",
                    extra={
                        "console_message": "Camera framing changed — run `entity setup hardware`"
                    },
                )
                return False

            if clean_restart and rig.reference_check is not None:
                if os.environ.get("ENTITY_RESUME_SETUP_ONLY") != "1":
                    return rig.reference_check.prepare()
                rig.reference_check.cancel_for_setup()

            # The tip rests at the park spot, not the calibrated origin that
            # arm.setup() just assumed — re-pin the frame from it (see
            # restore_park_origin). The sanity tap below catches the cases where
            # the tip didn't hold that spot (killed mid-move, power yank, arm
            # bumped).
            if not rig.restore_park_origin():
                log.error(
                    "%s: reference park unconfirmed; use manual hardware setup", flag
                )
                return False
            if verify:
                if sys.stdin.isatty():
                    log.info(
                        "Open or refresh /bridge on the phone (foreground, unlocked) "
                        "— waiting up to %ss for steady polling",
                        BRIDGE_WAIT_TIMEOUT,
                        extra={"event": "bridge.waiting", "console": True},
                    )
                    if not rig.require_bridge().wait_for_connection(
                        BRIDGE_WAIT_TIMEOUT, BRIDGE_SETTLE_SECONDS
                    ):
                        log.error(
                            f"{flag}: /bridge page not polling within "
                            f"{BRIDGE_WAIT_TIMEOUT}s — open or refresh /bridge on the phone."
                        )
                        return False

                park_after_resume = False
                if not calib.wait_for_screen_dimension(BRIDGE_WAIT_TIMEOUT):
                    log.error(
                        "%s: the phone has not reported its current viewport", flag
                    )
                    return False
                live_size = calib.screen_dimension
                expected_size = cal.screen_dimension
                if (
                    live_size is None
                    or expected_size is None
                    or any(
                        live_size.get(key) != expected_size.get(key)
                        for key in (
                            "width",
                            "height",
                            "viewport_width",
                            "viewport_height",
                        )
                        if key in expected_size
                    )
                ):
                    log.error(
                        "%s: phone viewport differs from calibration; run phone setup",
                        flag,
                    )
                    return False
                park_after_resume = True
                if not _sanity(controller, calib, phone):
                    # _sanity logged the specific diagnosis.
                    return False
            else:
                log.info(
                    f"{flag}: trusting the parked arm — skipping bridge wait, "
                    "sanity tap, and home-screen swipe"
                )
        finally:
            # Passive resumes and viewport rejections leave the carriage in place.
            if park_after_resume and rig.origin_pinned:
                try:
                    rig.park(nearest=False)
                except Exception:
                    log.exception(f"{flag}: auto-park after resume failed")
    # A maintenance restart during setup can restore a verified mapping while
    # the operator still has unfinished steps, e.g. AssistiveTouch.
    if not verify and (
        not cal.precision_verified or os.environ.get("ENTITY_RESUME_SETUP_ONLY") == "1"
    ):
        log.info("Restored setup and work coordinates; continuing operator setup")
        return True
    if verify:
        # Match setup.py's final step: send the phone home (swipe from
        # bottom), then flip ready. home_screen's engaged() context auto-parks
        # the arm off-screen on exit, so nothing is hovering over the glass
        # afterward.
        controller.home_screen()
    # Settle the camera, then flip ready — become_ready owns that order
    # (under --warm-start the home screen is showing — the dark scene that
    # exposes AE failure; under --hot-start whatever's on screen still
    # beats not checking at all). Synchronous is fine: try_resume already
    # runs on a background thread, and the settle half is fail-open +
    # bounded by frame-wait timeouts.
    if not controller.become_ready(park_for_camera=verify):
        log.warning(f"{flag}: readiness was not confirmed; retry when hardware is idle")
        return False
    log.info(f"{flag}: resumed from bundle (cam={cam_index}) — MCP tools ready")
    return True
