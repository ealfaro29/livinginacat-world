"""An unattended Pi service may trust only the previous verified reference park."""

import importlib
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import MagicMock, Mock

import numpy as np
import pytest

from entity.core import Entity
from entity.core.calibration import PARK_PCT, Calibration
from entity.core.calibration.transforms import ViewportShift
from entity.core.orchestration.rig import HardwareRig
from entity.core.server import warm_start


def profile():
    return Calibration(
        viewport_shift=ViewportShift(0, 0, 1, 32, 64),
        pct_to_grbl=np.array([[60.0, 0, -30], [0.0, -140, 70]]),
        pct_to_cam=np.array([[1.0, 0, 0], [0.0, 1, 0]]),
        screen_dimension={
            "width": 32,
            "height": 64,
            "viewport_width": 32,
            "viewport_height": 64,
        },
        cam_rotation=-1,
        cam_index=0,
        cam_size=(32, 64),
        precision_verified=True,
    )


def make_shutdown_rig(tmp_path):
    rig = HardwareRig()
    rig._away_marker = tmp_path / "reference-unconfirmed"
    rig.begin_managed_restart()
    rig.calibration = profile()
    arm = Mock(port="/dev/model-board", command_channel_ready=True)
    arm.position.return_value = rig.calibration.pct_to_grbl_mm(*PARK_PCT)
    rig._arm = arm
    rig._cam = Mock()
    rig._origin_pinned = True
    rig._mark_away()
    return rig, arm


def restart(
    tmp_path, monkeypatch, *, calibration=None, port="/dev/model-board", clean=True
):
    app = Entity()
    rig = app.rig
    rig._away_marker = tmp_path / "reference-unconfirmed"
    arm = Mock(port=port, command_channel_ready=True)
    cam = Mock()
    cam.peek.return_value = np.zeros((64, 32, 3), dtype=np.uint8)
    monkeypatch.setattr("entity.core.orchestration.rig.StylusArm", lambda: arm)
    monkeypatch.setattr(
        "entity.core.orchestration.rig.Camera", lambda *args, **kwargs: cam
    )
    monkeypatch.setattr(Calibration, "load", lambda: calibration or profile())
    monkeypatch.setattr(app.perception, "tune_now", Mock())
    sanity = Mock(
        side_effect=AssertionError("unattended boot must never run calibration taps")
    )
    monkeypatch.setattr(warm_start, "_sanity", sanity)
    home = Mock(side_effect=AssertionError("unattended boot must never swipe"))
    monkeypatch.setattr(app, "home_screen", home)
    resumed = warm_start.try_resume(
        None,
        verify=False,
        clean_restart=clean,
        controller=app,
        calib=MagicMock(),
        phone=Mock(),
    )
    arm.rapid_to.assert_not_called()
    arm.return_to_origin.assert_not_called()
    sanity.assert_not_called()
    home.assert_not_called()
    return rig, arm, resumed


def test_verified_shutdown_reconnects_once_without_moving_and_crash_cannot_replay(
    tmp_path, monkeypatch
):
    old, old_arm = make_shutdown_rig(tmp_path)
    old.shutdown()
    old_arm.position.assert_called_once_with(require_work_frame=True)
    rig, arm, resumed = restart(tmp_path, monkeypatch)
    assert resumed and rig.origin_pinned and rig.ready
    arm.set_work_position.assert_called_once_with(*profile().pct_to_grbl_mm(*PARK_PCT))
    # Power cut even before an excursion creates an away marker.
    cold, arm, resumed = restart(tmp_path, monkeypatch)
    assert not resumed and not cold.origin_pinned and not cold.ready
    arm.set_work_position.assert_not_called()


def test_explicit_first_migration_boot_can_hand_a_verified_park_to_the_strict_service(
    tmp_path, monkeypatch
):
    # This boot is selected by the operator after independently checking the
    # physical reference on a legacy installation. The systemd mode never selects it.
    monkeypatch.setenv("ENTITY_ON_DEMAND", "1")
    manual, arm, resumed = restart(tmp_path, monkeypatch, clean=False)
    assert resumed
    arm.position.return_value = manual.calibration.pct_to_grbl_mm(*PARK_PCT)
    manual.shutdown()
    arm.position.assert_called_once_with(require_work_frame=True)
    strict, reconnected, resumed = restart(tmp_path, monkeypatch)
    assert resumed and strict.ready
    reconnected.rapid_to.assert_not_called()


@pytest.mark.parametrize(
    "situation",
    [
        "legacy",
        "away",
        "wrong-position",
        "changed-profile",
        "other-board",
        "unverified",
        "failed-lift",
        "failed-close",
        "timeout",
    ],
)
def test_missing_or_conflicting_shutdown_evidence_never_marks_ready(
    tmp_path, monkeypatch, situation
):
    updated = profile()
    if situation != "legacy":
        rig, arm = make_shutdown_rig(tmp_path)
        if situation == "wrong-position":
            arm.position.return_value = (0, 0)
        if situation == "failed-lift":
            arm.lift_stylus.side_effect = OSError("disconnected")
        if situation == "failed-close":
            arm.close.side_effect = OSError("disconnected")
        if situation == "timeout":
            rig.acquire()
            try:
                with ThreadPoolExecutor(max_workers=1) as workers:
                    workers.submit(rig.shutdown, 0).result(timeout=2)
            finally:
                rig.release()
        else:
            rig.shutdown()
        if situation == "failed-lift":
            arm.rapid_to.assert_not_called()
        if situation == "away":
            rig._away_marker.touch()
        if situation == "changed-profile":
            updated.pct_to_grbl[0, 2] += 1
        if situation == "unverified":
            updated.precision_verified = False
    cold, arm, resumed = restart(
        tmp_path,
        monkeypatch,
        calibration=updated,
        port="/dev/other" if situation == "other-board" else "/dev/model-board",
    )
    assert not resumed and not cold.origin_pinned and not cold.ready
    assert cold.calibration.complete
    arm.set_work_position.assert_not_called()


def test_unpinned_service_shutdown_keeps_an_uncalibrated_arm_still(tmp_path):
    rig = HardwareRig()
    rig._away_marker = tmp_path / "reference-unconfirmed"
    rig.begin_managed_restart()
    arm = Mock()
    rig._arm = arm
    rig.shutdown()
    arm.lift_stylus.assert_called_once()
    arm.close.assert_called_once()
    arm.rapid_to.assert_not_called()
    arm.return_to_origin.assert_not_called()
    assert not (tmp_path / "park-receipt.sqlite3").exists()


def test_service_mode_is_passive_and_keeps_serving_when_reference_is_missing(
    monkeypatch,
):
    server = importlib.import_module("entity.cli.server")
    monkeypatch.setenv("ENTITY_RESUME_CLEAN", "1")
    monkeypatch.setattr(
        server.threading, "Thread", lambda *, target, daemon: Mock(start=target)
    )
    monkeypatch.setattr(warm_start, "wait_for_port", lambda *_: True)
    resume = Mock(return_value=False)
    monkeypatch.setattr(warm_start, "try_resume", resume)
    interrupted = Mock(side_effect=AssertionError("setup portal must remain available"))
    monkeypatch.setattr(server._thread, "interrupt_main", interrupted)
    server._start_hardware_bringup(
        "127.0.0.1",
        8048,
        warm_start=False,
        hot_start=False,
        cam_index=None,
        auto_calibrate=False,
        no_setup_hardware=True,
    )
    assert resume.call_args.kwargs["verify"] is False
    assert resume.call_args.kwargs["clean_restart"] is True
    interrupted.assert_not_called()
