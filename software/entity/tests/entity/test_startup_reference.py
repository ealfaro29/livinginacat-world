from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from entity.core.bridge.calib import CalibrationState
from entity.core.calibration.state import Calibration
from entity.core.geometry import ViewportShift, apply_affine, invert_affine
from entity.core.geometry.travel import contains
from entity.core.orchestration.rig import HardwareRig
from entity.entity import startup_reference as probe

DIM = {"viewport_width": 320, "viewport_height": 640, "width": 320, "height": 640}
MM = np.array([[64.0, 0.0, -32.0], [0.0, -140.0, 70.0]])
CAM = np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])
LIMITS = {
    "top-left": (-42.0, 83.0),
    "top-right": (42.0, 83.0),
    "bottom-right": (42.0, -80.0),
    "bottom-left": (-42.0, -80.0),
}


class RigSimulation:
    """The physical gantry never teleports on G92; an observed touch uses its real position."""

    def __init__(self, tmp_path):
        self.rig = rig = HardwareRig()
        self.calib = CalibrationState()
        self.calib.viewport_shift = ViewportShift(0, 0, 1, 320, 640)
        self.calib.screen_dimension = DIM.copy()
        self.rig.calibration = Calibration(
            self.calib.viewport_shift,
            -1,
            MM.copy(),
            CAM.copy(),
            (320, 640),
            screen_dimension=DIM.copy(),
            precision_verified=True,
            travel_limits=LIMITS.copy(),
        )
        rig._away_marker = tmp_path / "away"
        rig._arm = self
        rig._cam = SimpleNamespace(wait_frames=lambda n, timeout: True, peek=self.frame)
        self.rig._origin_pinned = False
        self.command_channel_ready = True
        self.mode = "bridge"
        self.ack = True
        self.dot_shift_px = 0
        self.blank = False
        self.false_report = None
        self.extra_touch = False
        self.no_touch = False
        self.lose_ack_after_move = False
        self.phase_ids = []
        self.moves = []
        self.rebases = []
        self.strikes = 0
        self.releases = 0
        self.travel_limits = None
        self.mm = np.array(
            [-45.0, 86.0]
        )  # True hard stop, 3 mm beyond each taught edge.
        self.work = np.zeros(2)

    def displayed(self, mode, phase_id=None):
        return (
            self.ack
            and self.mode == mode
            and (mode == "bridge" or self.calib.get_state()["phase_id"] == phase_id)
        )

    def set_mode(self, mode, phase=None, **kw):
        self.calib.set_phase(phase or "idle", **kw)
        self.mode = mode
        if phase:
            self.phase_ids.append(self.calib.get_state()["phase_id"])

    def frame(self):
        frame = np.zeros((640, 320, 3), np.uint8)
        if not self.blank:
            x, y = self.calib.dot_position
            cv2.circle(
                frame,
                (round(x * 320 + self.dot_shift_px), round(y * 640)),
                15,
                (0, 128, 255),
                -1,
            )
        return frame

    def position(self, *, require_work_frame=False):
        assert require_work_frame
        return tuple(self.work)

    def set_work_position(self, x, y):
        self.rebases.append((x, y))
        self.work = np.array([x, y])

    def rapid_to(self, x, y):
        assert not self.rig.origin_pinned
        assert contains(self.travel_limits, (x, y))
        self.moves.append((x, y))
        cmd = np.array([x, y])
        self.mm += cmd - self.work
        self.work = cmd
        if self.lose_ack_after_move:
            self.ack = False

    def lift_stylus(self):
        self.releases += 1

    def wait_idle(self, timeout=2):
        pass

    def tap(self, duration):
        self.strikes += 1
        if self.no_touch:
            return
        x, y = apply_affine(invert_affine(self.rig.calibration.pct_to_grbl), *self.mm)
        touch = {"x": x, "y": y, "phase_id": self.phase_ids[-1]}
        if self.false_report:
            touch = self.false_report(self.strikes, touch)
        self.calib.report_touch(touch)
        if self.extra_touch:
            self.calib.report_touch(touch)

    def run(self, **kw):
        with self.rig.locked():
            return probe.verify_startup_offset(self.rig, self.calib, self, **kw)


@pytest.fixture
def sim(tmp_path, monkeypatch):
    monkeypatch.setattr(probe, "OPTICAL_INTERVAL_SECONDS", 0)
    return RigSimulation(tmp_path)


def test_real_stop_is_estimated_then_corrected_from_contact(sim):
    assert sim.run() == {
        "offset_mm": pytest.approx([-3.0, 3.0]),
        "residual_mm": pytest.approx(0.0),
    }
    assert sim.rig.origin_pinned and not sim.rig.ready
    assert sim.mode == "bridge" and sim.strikes == 2 and sim.releases >= 1
    np.testing.assert_allclose(
        sim.moves, [apply_affine(MM, *target) for target in probe.TARGETS]
    )
    assert sim.phase_ids[0] != sim.phase_ids[1]
    assert sim.rebases[0] == LIMITS["top-left"] and sim.rebases[1] == pytest.approx(
        (-3, 3)
    )
    assert sim.rig._away_marker.exists()
    assert (
        sim.rig.calibration.precision_verified
        and sim.rig.calibration.travel_limits == LIMITS
    )
    assert sim.travel_limits == LIMITS and np.array_equal(
        sim.rig.calibration.pct_to_grbl, MM
    )


def test_touch_correction_uses_calibrated_axes_on_rotated_machine(sim):
    affine = np.array([[2.0, -68.0, 33.0], [118.0, 3.0, -60.5]])
    sim.rig.calibration.pct_to_grbl = affine.copy()
    result = sim.run()
    assert result["offset_mm"] == pytest.approx([-3, 3])
    assert result["residual_mm"] == pytest.approx(0)
    assert sim.moves == [
        apply_affine(affine, *target)
        for target in (probe.TARGETS[0], probe.COMPACT_SECOND_TARGET)
    ]
    assert np.array_equal(sim.rig.calibration.pct_to_grbl, affine)


def test_clean_receipt_seed_not_relabelled_as_mechanical_stop(sim):
    sim.rig._origin_pinned = True
    sim.mm = np.array([-38.4, 77.0])
    sim.work = sim.mm.copy()
    assert sim.run()["offset_mm"] == pytest.approx([0, 0])
    assert len(sim.rebases) == 1 and sim.strikes == 2


@pytest.mark.parametrize(
    ("fault", "error", "moves", "taps"),
    [
        ("no_limits", "reference_geometry", 0, 0),
        ("wrong_viewport", "reference_geometry", 0, 0),
        ("missing_bridge", "bridge_unavailable", 0, 0),
        ("no_dot", "target_unconfirmed", 0, 0),
        ("displaced_dot", "target_unconfirmed", 0, 0),
        ("old_ack", "target_unconfirmed", 0, 0),
        ("lost_ack", "target_unconfirmed", 1, 0),
        ("no_contact", "touch_unconfirmed", 1, 1),
        ("multiple_contacts", "touch_unconfirmed", 1, 1),
        ("stale_contact", "touch_unconfirmed", 1, 1),
        ("excess_error", "offset_too_large", 1, 1),
        ("verification_drift", "reference_residual", 2, 2),
    ],
)
def test_failed_probe_never_parks_replays_or_admits_queue(
    sim, fault, error, moves, taps, monkeypatch
):
    if fault == "no_limits":
        sim.rig.calibration.travel_limits = {}
    elif fault == "wrong_viewport":
        sim.calib.screen_dimension["viewport_height"] -= 80
    elif fault == "missing_bridge":
        sim.ack = False
    elif fault == "no_dot":
        sim.blank = True
    elif fault == "displaced_dot":
        sim.dot_shift_px = 20
    elif fault == "old_ack":
        sim.displayed = lambda mode, phase_id=None: mode == "bridge"
        monkeypatch.setattr(probe, "DISPLAY_WAIT_SECONDS", 0)
    elif fault == "lost_ack":
        sim.lose_ack_after_move = True
    elif fault == "no_contact":
        sim.no_touch = True
        sim.calib.wait_touch = lambda timeout: None
    elif fault == "multiple_contacts":
        sim.extra_touch = True
    elif fault == "stale_contact":
        sim.false_report = lambda n, t: t | {"phase_id": t["phase_id"] - 1}
    elif fault == "excess_error":
        sim.mm -= np.array([8.0, 0.0])
    elif fault == "verification_drift":
        sim.false_report = lambda n, t: t | {"x": t["x"] + (0.05 if n == 2 else 0)}
    with pytest.raises(probe.StartupReferenceError, match=error) as failure:
        sim.run()
    if fault == "excess_error":
        assert failure.value.measurements == {"offset_mm": pytest.approx([-11.0, 3.0])}
    elif fault == "verification_drift":
        assert failure.value.measurements == {
            "offset_mm": pytest.approx([-3.0, 3.0]),
            "residual_mm": pytest.approx(3.2),
        }
    else:
        assert failure.value.measurements == {}
    assert not sim.rig.origin_pinned and not sim.rig.ready
    assert sim.strikes == taps and len(sim.moves) == moves and sim.mode == "bridge"
    assert sim.rig.calibration.precision_verified and np.array_equal(
        sim.rig.calibration.pct_to_grbl, MM
    )


def test_cancellation_after_first_contact_has_no_cleanup_move_or_pin(sim):
    def cancel():
        if sim.strikes:
            raise probe.StartupReferenceError("reference_cancelled")

    with pytest.raises(probe.StartupReferenceError, match="reference_cancelled"):
        sim.run(check_active=cancel)
    assert len(sim.moves) == 1 and sim.strikes == 1 and len(sim.rebases) == 1
    assert not sim.rig.origin_pinned and sim.mode == "bridge"


def test_disconnected_arm_after_first_contact_revokes_prior_pin(sim):
    sim.rig._origin_pinned = True

    def disconnect():
        if sim.strikes:
            sim.command_channel_ready = False

    with pytest.raises(probe.StartupReferenceError, match="hardware_unavailable"):
        sim.run(check_active=disconnect)
    assert len(sim.moves) == 1 and sim.strikes == 1
    assert not sim.rig.origin_pinned and sim.mode == "bridge"


def test_requires_same_thread_rig_lock(sim):
    with pytest.raises(RuntimeError, match="lock not held"):
        probe.verify_startup_offset(sim.rig, sim.calib, sim)
    assert not sim.moves and not sim.rebases


def test_second_target_camera_failure_retains_the_valid_first_measurement(sim):
    original = sim.rig.cam.peek
    sim.rig.cam.peek = lambda: None if sim.strikes else original()
    with pytest.raises(
        probe.StartupReferenceError, match="target_unconfirmed"
    ) as failure:
        sim.run()
    assert failure.value.measurements == {"offset_mm": pytest.approx([-3.0, 3.0])}
    assert not sim.rig.origin_pinned and sim.strikes == 1


def test_second_dot_waits_through_transient_occlusion_without_a_new_phase(sim):
    samples = []

    def frame():
        target = sim.calib.dot_position
        samples.append(target)
        sim.blank = (
            target == probe.TARGETS[1] and samples.count(target) < probe.OPTICAL_FRAMES
        )
        return sim.frame()

    sim.rig.cam.peek = frame
    assert sim.run()["residual_mm"] == pytest.approx(0)
    assert samples == [probe.TARGETS[0]] + [probe.TARGETS[1]] * probe.OPTICAL_FRAMES
    assert len(sim.phase_ids) == len(sim.moves) == sim.strikes == 2


def test_occluded_second_dot_selects_another_interior_dot_before_moving(sim):
    photographs = []

    def frame():
        dot = sim.calib.dot_position
        photographs.append((dot, len(sim.moves), sim.strikes))
        sim.blank = dot == probe.TARGETS[1]
        return sim.frame()

    sim.rig.cam.peek = frame
    assert sim.run()["residual_mm"] == pytest.approx(0)
    alternate = photographs[-1][0]
    assert alternate == probe.SECOND_TARGET_ALTERNATE and alternate != probe.TARGETS[1]
    assert photographs == [
        (probe.TARGETS[0], 0, 0),
        *([(probe.TARGETS[1], 1, 1)] * probe.OPTICAL_FRAMES),
        (alternate, 1, 1),
    ]
    np.testing.assert_allclose(
        sim.moves, [apply_affine(MM, *p) for p in (probe.TARGETS[0], alternate)]
    )
    assert len(set(sim.phase_ids)) == 3 and sim.strikes == 2


@pytest.mark.parametrize(
    "mode", ["optical_mismatch", "stream_loss", "ack_loss", "no_visible_alternative"]
)
def test_unverified_second_dot_never_earns_another_strike(sim, mode):
    def frame():
        if sim.strikes:
            if mode == "optical_mismatch":
                sim.dot_shift_px = 15
            elif mode == "stream_loss":
                return None
            elif mode == "ack_loss":
                sim.ack = False
            else:
                sim.blank = True
        return sim.frame()

    sim.rig.cam.peek = frame
    with pytest.raises(
        probe.StartupReferenceError, match="target_unconfirmed"
    ) as failure:
        sim.run()
    assert len(sim.phase_ids) == (3 if mode == "no_visible_alternative" else 2)
    assert failure.value.measurements == {"offset_mm": pytest.approx([-3.0, 3.0])}
    assert not sim.rig.origin_pinned and sim.strikes == len(sim.moves) == 1


def test_outside_margin_optional_dot_does_not_block_the_preferred_dot(sim):
    # 0.87 leaves 10.4 mm clear, while 0.88 leaves only 9.6 mm.
    affine = np.array([[64.0, 0.0, -32.0], [0.0, -80.0, 40.0]])
    sim.rig.calibration.pct_to_grbl = affine
    assert sim.run()["residual_mm"] == pytest.approx(0.0)
    assert sim.moves == [apply_affine(affine, *point) for point in probe.TARGETS]
    assert sim.strikes == 2
