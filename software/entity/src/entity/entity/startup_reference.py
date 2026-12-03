"""Reconcile the GRBL work origin from the iPhone's measured contact, without seeking a stop."""

import logging
import math
import time

import numpy as np

from entity.common.logger.evidence import record_event
from entity.core.calibration._common import CAL_STRIKE_DURATION
from entity.core.calibration.parking import validate_taught_travel
from entity.core.calibration.validate import (
    MAX_REFERENCE_OFFSET_MM,
    _projected_dot_area,
)
from entity.core.geometry import apply_affine, invert_affine, validate_affine
from entity.core.geometry.travel import contains, read_marks, read_point
from entity.core.vision.grid_detect import detect_orange_dot

log = logging.getLogger(__name__)

# The taught corner leaves 2–3 mm per axis before the hard stop. Only a
# translation of this scale is recoverable from its provisional work frame.
MAX_OFFSET_MM = MAX_REFERENCE_OFFSET_MM
MAX_RESIDUAL_MM = 1.5
CAMERA_TOLERANCE_MM = 2.0
MIN_EDGE_MARGIN_MM = 10.0
# Both lower locations were observed with Alfonsito stationary over the center.
TARGETS = ((0.50, 0.50), (0.68, 0.87))
SECOND_TARGET_ALTERNATE = (0.30, 0.88)
COMPACT_SECOND_TARGET = (0.68, 0.69)
# The first contact animation lasts up to 940 ms. Read immediately on the
# fast path, then sample across its lifetime before declaring a dot occluded.
OPTICAL_FRAMES = 4
OPTICAL_INTERVAL_SECONDS = 0.35
DISPLAY_WAIT_SECONDS = 5.0


class StartupReferenceError(RuntimeError):
    """Operator-facing failure code and completed measurements from this attempt."""

    def __init__(self, code: str, *, measurements: dict | None = None):
        super().__init__(code)
        self.measurements = dict(measurements or {})


def _check_viewport(cal, calib):
    expected, live = cal.screen_dimension, calib.screen_dimension
    fields = ("viewport_width", "viewport_height", "width", "height", "dpr")
    if (
        calib.viewport_shift != cal.viewport_shift
        or not live
        or not expected
        or any(live.get(field) != expected.get(field) for field in fields)
    ):
        raise StartupReferenceError("reference_geometry")


def _probe_points(cal, calib):
    if not cal.complete or not cal.precision_verified:
        raise StartupReferenceError("reference_geometry")
    _check_viewport(cal, calib)
    try:
        validate_affine(cal.pct_to_grbl)
        validate_affine(cal.pct_to_cam)
        limits = read_marks(cal.travel_limits)
        validate_taught_travel(cal.pct_to_grbl, limits)
        norms = np.linalg.norm(invert_affine(cal.pct_to_grbl)[:, :2], axis=1)
        targets = []
        for i, (vx, vy) in enumerate(
            (*TARGETS, SECOND_TARGET_ALTERNATE, COMPACT_SECOND_TARGET)
        ):
            if (vx, vy) == COMPACT_SECOND_TARGET and len(targets) >= 2:
                # Use the compact layout only if both lower dots would be too close to glass edges.
                break
            sx, sy = calib.viewport_pct_to_screenshot_pct(vx, vy)
            mm = apply_affine(cal.pct_to_grbl, sx, sy)
            margin = min(min(sx, 1 - sx) / norms[0], min(sy, 1 - sy) / norms[1])
            separate = not targets or math.dist(targets[0][2], mm) >= MIN_EDGE_MARGIN_MM
            if margin >= MIN_EDGE_MARGIN_MM and contains(limits, mm) and separate:
                targets.append(((vx, vy), (sx, sy), mm))
            elif i == 0:
                raise ValueError("insufficient_probe_margin")
        if len(targets) < 2:
            raise ValueError("no_independent_verification_target")
    except (KeyError, ValueError, TypeError, ZeroDivisionError) as exc:
        raise StartupReferenceError("reference_geometry") from exc
    return limits, targets


def _camera_target(cam, cal, calib, screen, target_mm, phase_id, current):
    # Post-render acknowledgement precedes this new frame. The saved camera
    # affine must still explain the displayed dot before the tip moves.
    w, h = cal.cam_size
    cx, cy = apply_affine(cal.pct_to_cam, *screen)
    expected_px = (cx * w, cy * h)
    area = _projected_dot_area(calib, cal.pct_to_cam, (w, h))
    frames_seen = 0
    for index in range(OPTICAL_FRAMES):
        if index:
            time.sleep(OPTICAL_INTERVAL_SECONDS)
        current()
        frame = cam.peek() if cam.wait_frames(2, timeout=1.5) else None
        current()
        if frame is None:
            continue
        if frame.shape[:2] != (h, w):
            log.warning(
                "Reference dot phase=%s unexpected frame size=%s expected=%s",
                phase_id,
                frame.shape[:2],
                (h, w),
            )
            raise StartupReferenceError("target_unconfirmed")
        frames_seen += 1
        center = detect_orange_dot(
            frame, near=expected_px, max_dist=0.09 * min(w, h), expected_area=area
        )
        if center is None:
            continue
        pct = apply_affine(invert_affine(cal.pct_to_cam), center[0] / w, center[1] / h)
        measured = apply_affine(cal.pct_to_grbl, *pct)
        error_mm = math.dist(measured, target_mm)
        # A displaced candidate is evidence against the camera geometry.
        # Never substitute a different point after observing this discrepancy.
        log.log(
            logging.INFO if error_mm <= CAMERA_TOLERANCE_MM else logging.WARNING,
            "Reference dot phase=%s frame=%s target_mm=%s expected_px=%s detected_px=%s error_mm=%.3f",
            phase_id,
            index + 1,
            target_mm,
            expected_px,
            center,
            error_mm,
        )
        if error_mm <= CAMERA_TOLERANCE_MM:
            return True
        raise StartupReferenceError("target_unconfirmed")
    log.warning(
        "Reference dot phase=%s target_mm=%s expected_px=%s unseen; received %d/%d fresh frames",
        phase_id,
        target_mm,
        expected_px,
        frames_seen,
        OPTICAL_FRAMES,
    )
    if frames_seen != OPTICAL_FRAMES:
        # Stream loss cannot establish occlusion. Preserve the failed check.
        raise StartupReferenceError("target_unconfirmed")
    return False


def _work_position(arm, expected):
    if not math.dist(arm.position(require_work_frame=True), expected) <= 0.1:
        raise StartupReferenceError("hardware_unavailable")


def _measure(arm, cam, cal, calib, phone, candidates, check_active):
    def current():
        check_active()
        _check_viewport(cal, calib)
        if not phone.displayed("calibrate", phase_id):
            log.warning("Reference dot phase=%s no longer acknowledged", phase_id)
            raise StartupReferenceError("target_unconfirmed")

    for viewport, screen, target_mm in candidates:
        check_active()
        phone.set_mode(
            "calibrate",
            phase="dot",
            dot_x=viewport[0],
            dot_y=viewport[1],
            require_visible=True,
        )
        phase_id = calib.get_state()["phase_id"]
        deadline = time.monotonic() + DISPLAY_WAIT_SECONDS
        while not phone.displayed("calibrate", phase_id):
            check_active()
            if time.monotonic() >= deadline:
                log.warning("Reference dot phase=%s was not acknowledged", phase_id)
                raise StartupReferenceError("target_unconfirmed")
            time.sleep(0.05)
        if _camera_target(cam, cal, calib, screen, target_mm, phase_id, current):
            break
    else:
        raise StartupReferenceError("target_unconfirmed")
    current()
    arm.rapid_to(*target_mm)
    arm.wait_idle()
    _work_position(arm, target_mm)
    current()
    if calib.flush_touches():
        raise StartupReferenceError("touch_unconfirmed")
    # One strike per rendered phase. Never replay a missed or ambiguous touch.
    arm.tap(duration=CAL_STRIKE_DURATION)
    got = calib.wait_touch(timeout=2.0)
    touches = calib.flush_touches()
    current()
    if (
        not got
        or len(touches) != 1
        or touches[0] != got
        or got.get("phase_id") != phase_id
    ):
        raise StartupReferenceError("touch_unconfirmed")
    try:
        x, y = read_point((got.get("x"), got.get("y")))
    except ValueError as exc:
        raise StartupReferenceError("touch_unconfirmed") from exc
    if not (0 <= x <= 1 and 0 <= y <= 1):
        raise StartupReferenceError("touch_unconfirmed")
    measured = apply_affine(cal.pct_to_grbl, x, y)
    record_event(
        "startup_reference.touch",
        phase_id=phase_id,
        target_mm=target_mm,
        measured_mm=measured,
    )
    return target_mm, measured


def verify_startup_offset(rig, calib, phone, *, check_active=lambda: None):
    """Caller owns rig.locked(). The caller parks and enables tasks only after success.

    An existing proven pin may seed a clean service restart. Otherwise the
    operator places the toolhead at the mechanical rear-left stop before this
    run. Its inset taught corner is only an estimate until a touch confirms it.
    """
    rig.assert_locked()
    pinned = rig.origin_pinned
    rig.begin_reference_probe()
    cal, arm, cam = rig.calibration, rig.arm, rig.cam
    measurements = {}

    def active():
        check_active()
        if (
            arm is None
            or cam is None
            or rig.arm is not arm
            or rig.cam is not cam
            or not rig.hardware_ready
        ):
            raise StartupReferenceError("hardware_unavailable")
        if rig.calibration is not cal:
            raise StartupReferenceError("reference_geometry")

    try:
        active()
        limits, targets = _probe_points(cal, calib)
        if not phone.displayed("bridge"):
            raise StartupReferenceError("bridge_unavailable")
        arm.wait_idle(timeout=2)
        active()
        # Release before any XY move. Both proposed points are deep inside
        # the phone; the gantry is never driven towards the mechanical stop.
        arm.lift_stylus()
        arm.travel_limits = cal.travel_limits
        if not pinned:
            arm.set_work_position(*limits["top-left"])
            _work_position(arm, limits["top-left"])
        try:
            target_mm, measured = _measure(
                arm, cam, cal, calib, phone, targets[:1], active
            )
            offset = [a - b for a, b in zip(measured, target_mm, strict=True)]
            measurements["offset_mm"] = offset
            if math.hypot(*offset) > MAX_OFFSET_MM or not contains(limits, measured):
                raise StartupReferenceError("offset_too_large")
            active()
            # The arm is still at the measured point. Shift GRBL's work
            # coordinates there; never translate the saved affine or limits.
            arm.set_work_position(*measured)
            _work_position(arm, measured)
            target_mm, measured = _measure(
                arm, cam, cal, calib, phone, targets[1:], active
            )
            residual = math.dist(measured, target_mm)
            measurements["residual_mm"] = residual
            if not residual <= MAX_RESIDUAL_MM:
                raise StartupReferenceError("reference_residual")
        finally:
            phone.set_mode("bridge")
        active()
        rig.confirm_reference_probe(arm, cal)
        return measurements
    except StartupReferenceError as exc:
        exc.measurements.update(measurements)
        raise
    except (RuntimeError, OSError) as exc:
        raise StartupReferenceError(
            "hardware_unavailable", measurements=measurements
        ) from exc
