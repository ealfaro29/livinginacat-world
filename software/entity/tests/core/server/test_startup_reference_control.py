import json
import sqlite3
import threading
from contextlib import closing
from unittest.mock import Mock

import pytest

from entity.core import Entity
from entity.core.calibration import park_receipt
from entity.entity import reference_control, startup_reference
from tests.core.server.test_managed_restart import profile


def boot(
    tmp_path,
    monkeypatch,
    *,
    boot_id="boot-a",
    receipt=False,
    polling=False,
    geometry=True,
    port="/dev/controller",
    camera_shift=0,
    managed=True,
):
    hardware = Entity()
    rig = hardware.rig
    rig._away_marker = tmp_path / "reference-unconfirmed"
    rig._managed_restart = managed
    rig.calibration = profile()
    rig.calibration.pct_to_cam[0, 2] += camera_shift
    if geometry:
        rig.calibration.travel_limits = {
            "top-left": (-40, 83),
            "top-right": (40, 83),
            "bottom-right": (40, -83),
            "bottom-left": (-40, -83),
        }
    rig._arm = Mock(port=port, command_channel_ready=True)
    rig._cam = Mock()
    rig.park = Mock(return_value=(-40, 83))
    hardware.perception.tune_now = Mock()
    if receipt:
        rig._restart_proof = park_receipt.signature(rig.calibration, port)
        rig._away_marker.unlink(missing_ok=True)
    phone = Mock()
    phone.displayed.return_value = False
    ref = reference_control.StartupReference(hardware, Mock(), phone, tmp_path)
    ref.boot = boot_id
    rig.reference_check = ref
    if not polling:
        monkeypatch.setattr(ref, "_watch", lambda: None)
    with rig.locked():
        ref.prepare()
    assert not rig.ready
    return ref


def confirm(ref):
    body = {"action": "verify", "at_rear_left": True, "attempt": ref.attempt}
    ref.confirm(body)
    return body


def successful(monkeypatch, ref):
    def probe(rig, calib, phone, *, check_active):
        assert not rig.ready
        with closing(sqlite3.connect(ref.path)) as db:
            assert db.execute("SELECT result FROM reference").fetchone() == (
                "checking",
            )
        check_active()
        rig.begin_reference_probe()
        rig.confirm_reference_probe(rig.arm, rig.calibration)
        return {"offset_mm": [-1, 2], "residual_mm": 0.2}

    monkeypatch.setattr(startup_reference, "verify_startup_offset", probe)
    ref.phone.displayed.return_value = True
    ref._try_check()
    assert ref.rig.ready and ref.status()["residual_mm"] == 0.2


def test_first_install_requires_intent_then_new_boot_uses_stop_even_with_clean_receipt(
    tmp_path, monkeypatch
):
    first = boot(tmp_path, monkeypatch, receipt=True)
    assert first.state == "needs_reference"
    first.phone.displayed.return_value = True
    first._try_check()
    first.rig.park.assert_not_called()
    previous = confirm(first)
    with pytest.raises(ValueError, match="attempt_changed"):
        first.confirm(previous)
    successful(monkeypatch, first)
    powered_on = boot(tmp_path, monkeypatch, boot_id="boot-b", receipt=True)
    assert (powered_on.state, powered_on.seed) == ("waiting_bridge", "rear_left")
    powered_on._try_check()
    powered_on.rig.park.assert_not_called()
    successful(monkeypatch, powered_on)
    powered_on.rig.arm.set_work_position.assert_not_called()  # no automatic restore_park_origin


def test_painted_page_can_report_dimensions_after_startup_ack(tmp_path, monkeypatch):
    ref = boot(tmp_path, monkeypatch)
    confirm(ref)
    ref.phone.displayed.return_value = True
    ref.calib.screen_dimension = None

    ref._try_check()
    assert ref.state == "waiting_bridge"
    assert not ref.rig.ready
    ref.rig.arm.set_work_position.assert_not_called()
    ref.rig.park.assert_not_called()

    ref.calib.screen_dimension = ref.rig.calibration.screen_dimension.copy()
    successful(monkeypatch, ref)


def test_clean_service_restart_can_use_its_park_or_override_with_placement(
    tmp_path, monkeypatch
):
    original = boot(tmp_path, monkeypatch)
    confirm(original)
    successful(monkeypatch, original)
    managed = boot(tmp_path, monkeypatch, receipt=True)
    assert managed.seed == "park"
    successful(monkeypatch, managed)
    managed.rig.arm.set_work_position.assert_called_once()
    manual = boot(tmp_path, monkeypatch, receipt=True)
    assert manual.seed == "park"
    confirm(manual)
    assert manual.seed == "rear_left"
    successful(monkeypatch, manual)
    manual.rig.arm.set_work_position.assert_not_called()


def test_clean_restart_after_new_calibration_still_requires_target_check(
    tmp_path, monkeypatch
):
    old = boot(tmp_path, monkeypatch)
    old._record("failed", {"error": "target_unconfirmed"})
    new = boot(tmp_path, monkeypatch, receipt=True, camera_shift=0.05)
    assert (new.state, new.seed) == ("waiting_bridge", "park")
    with closing(sqlite3.connect(new.path)) as db:
        assert db.execute("SELECT result FROM reference").fetchone() == ("unconfirmed",)
    new._try_check()
    new.rig.arm.set_work_position.assert_not_called()
    successful(monkeypatch, new)
    new.rig.arm.set_work_position.assert_called_once()


@pytest.mark.parametrize(
    "change",
    ["same_profile", "new_boot", "missing_boot", "crash", "unmanaged", "interrupted"],
)
def test_failed_reference_is_not_rehabilitated_by_an_uncertain_restart(
    tmp_path, monkeypatch, change
):
    boot_id = "" if change == "missing_boot" else "boot-a"
    old = boot(tmp_path, monkeypatch, boot_id=boot_id)
    old._record("checking" if change == "interrupted" else "failed")
    new = boot(
        tmp_path,
        monkeypatch,
        boot_id="boot-b" if change == "new_boot" else boot_id,
        receipt=change != "crash",
        managed=change != "unmanaged",
        camera_shift=0 if change == "same_profile" else 0.05,
    )
    assert (new.state, new.seed) == ("needs_reference", None)
    new.phone.displayed.return_value = True
    new._try_check()
    new.rig.arm.set_work_position.assert_not_called()
    new.rig.park.assert_not_called()


@pytest.mark.parametrize(
    "change",
    [
        "crash",
        "power_loss",
        "previous_failure",
        "interrupted_probe",
        "different_arm",
        "no_os_id",
    ],
)
def test_uncertain_restarts_cannot_dispatch_on_polls(tmp_path, monkeypatch, change):
    original = boot(tmp_path, monkeypatch)
    confirm(original)
    successful(monkeypatch, original)
    if change in ("previous_failure", "interrupted_probe"):
        original._record("failed" if change == "previous_failure" else "checking")
    new = boot(
        tmp_path,
        monkeypatch,
        boot_id={"crash": "boot-a", "no_os_id": ""}.get(change, "boot-b"),
        receipt=change not in ("crash", "power_loss"),
        port="/dev/another" if change == "different_arm" else "/dev/controller",
    )
    assert new.state == "needs_reference"
    new.phone.displayed.return_value = True
    new._try_check()
    new.rig.park.assert_not_called()
    assert not new.rig.ready


def test_failure_or_manual_setup_prevents_any_followup_park(tmp_path, monkeypatch):
    original = boot(tmp_path, monkeypatch)
    confirm(original)
    original.phone.displayed.return_value = True

    def failed(rig, *args, check_active):
        rig.begin_reference_probe()
        raise startup_reference.StartupReferenceError("target_unconfirmed")

    probe = Mock(side_effect=failed)
    monkeypatch.setattr(startup_reference, "verify_startup_offset", probe)
    original._try_check()
    assert original.state == "failed"
    for _ in range(2):
        original._try_check()
    assert probe.call_count == 1
    assert not original.rig.ready and not original.rig.origin_pinned
    confirm(original)

    def enter_setup(rig, *args, check_active):
        rig.begin_reference_probe()
        original.cancel_for_setup()
        check_active()
        pytest.fail("must stop before the next touch")

    probe.side_effect = enter_setup
    original._try_check()
    assert original.state == "setup"
    original.rig.park.assert_not_called()


def test_missing_measurements_leave_legacy_setup_available(tmp_path, monkeypatch):
    ref = boot(tmp_path, monkeypatch, geometry=False)
    assert ref.status()["error"] == "reference_geometry"
    assert ref.state == "unavailable"
    ref.rig.arm.set_work_position.assert_not_called()


def test_late_foreground_bridge_starts_check_without_holding_hardware(
    tmp_path, monkeypatch
):
    ref = boot(tmp_path, monkeypatch, polling=True)
    ran = threading.Event()

    def notify(rig, calib, phone, *, check_active):
        check_active()
        ran.set()
        raise startup_reference.StartupReferenceError("target_unconfirmed")

    monkeypatch.setattr(startup_reference, "verify_startup_offset", notify)
    confirm(ref)
    with ref.rig.locked():
        ref.phone.displayed.return_value = True
        ref.wake.set()
        assert not ran.wait(0.05)
    ref.wake.set()
    assert ran.wait(2)
    ref.cancel_for_setup()


async def test_operator_get_is_passive_and_stale_post_is_rejected(
    tmp_path, monkeypatch, fake_mcp, async_request
):
    ref = boot(tmp_path, monkeypatch)
    reference_control.register_reference(fake_mcp, ref.rig)
    endpoint = fake_mcp.get("/entity/api/reference")
    get = async_request()
    get.method = "GET"
    receipt = await endpoint(get)
    assert json.loads(receipt.body) == ref.status()
    ref.rig.arm.set_work_position.assert_not_called()
    assert ref.state == "needs_reference"
    request = async_request(
        {"action": "verify", "at_rear_left": True, "attempt": ref.attempt}
    )
    request.method = "POST"
    accepted = await endpoint(request)
    assert (
        accepted.status_code == 200
        and json.loads(accepted.body)["state"] == "waiting_bridge"
    )
    rejected = await endpoint(request)
    assert rejected.status_code == 409 and json.loads(rejected.body) == {
        "error": "attempt_changed"
    }
    ref.rig.park.assert_not_called()


def test_failed_check_keeps_available_measurements(tmp_path, monkeypatch):
    ref = boot(tmp_path, monkeypatch)
    confirm(ref)
    ref.phone.displayed.return_value = True
    failure = startup_reference.StartupReferenceError("offset_too_large")
    failure.measurements = {"offset_mm": [1.4, 7.8]}
    monkeypatch.setattr(
        startup_reference, "verify_startup_offset", Mock(side_effect=failure)
    )
    ref._try_check()
    assert ref.status()["offset_mm"] == [1.4, 7.8]
    assert "residual_mm" not in ref.status()
    with closing(sqlite3.connect(ref.path)) as db:
        result, detail = db.execute(
            "SELECT result, measurements FROM reference"
        ).fetchone()
    assert result == "failed" and json.loads(detail) == {
        "error": "offset_too_large",
        "offset_mm": [1.4, 7.8],
    }
    assert not ref.rig.ready
