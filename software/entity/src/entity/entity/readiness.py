"""Explain the dispatcher's readiness gate to the operator."""


def can_run_tasks(rig) -> bool:
    return bool(rig.ready and rig.hardware_ready and rig.calibration.precision_verified)


def task_readiness(rig) -> dict:
    if can_run_tasks(rig):
        return {"ready": True, "reason": "ready"}
    if not rig.arm_connected:
        reason = "arm_disconnected"
    elif rig.cam is None:
        reason = "camera_disconnected"
    elif (ref := getattr(rig, "reference_check", None)) is not None and ref.status()[
        "state"
    ] in ("starting", "needs_reference", "waiting_bridge", "checking", "failed"):
        reason = "startup_reference"
    elif not rig.origin_pinned:
        reason = "reference_unconfirmed"
    elif not rig.hardware_ready or not rig.calibration.precision_verified:
        reason = "calibration_required"
    else:
        reason = "setup_incomplete"
    return {"ready": False, "reason": reason}
