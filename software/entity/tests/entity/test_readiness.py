from types import SimpleNamespace

import pytest

from entity.entity.readiness import can_run_tasks, task_readiness


@pytest.mark.parametrize(
    ("arm", "camera", "reference", "mapped", "precision", "finished", "expected"),
    [
        (False, True, True, True, True, True, "arm_disconnected"),
        (True, False, True, True, True, True, "camera_disconnected"),
        (True, True, False, True, True, True, "reference_unconfirmed"),
        (True, True, True, False, False, False, "calibration_required"),
        (True, True, True, True, False, True, "calibration_required"),
        (True, True, True, True, True, False, "setup_incomplete"),
        (True, True, True, True, True, True, "ready"),
    ],
)
def test_reason_matches_queue_admission(
    arm, camera, reference, mapped, precision, finished, expected
):
    hardware = arm and camera and mapped
    rig = SimpleNamespace(
        arm_connected=arm,
        cam=object() if camera else None,
        origin_pinned=reference,
        hardware_ready=hardware,
        ready=finished and hardware and reference,
        calibration=SimpleNamespace(precision_verified=precision),
    )
    assert task_readiness(rig) == {"ready": can_run_tasks(rig), "reason": expected}
    assert can_run_tasks(rig) == (expected == "ready")
