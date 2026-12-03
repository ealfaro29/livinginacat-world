import hashlib
import json
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from entity.entity import home


@pytest.fixture
def phone(tmp_path, monkeypatch):
    directory = tmp_path / "home-views"
    directory.mkdir()
    monkeypatch.setattr(home.paths, "calibration_dir", lambda: tmp_path)
    layout = np.zeros((480, 240, 3), dtype=np.uint8)
    for x in (40, 96, 156, 196):
        for y in (64, 146, 230, 345, 435):
            cv2.circle(layout, (x, y), 17, (110, 160, 220), -1)
            cv2.line(layout, (x - 8, y - 9), (x + 8, y + 9), (240, 200, 30), 3)
    photo_center = [196 / 240, 435 / 480]
    cv2.circle(layout, (196, 435), 11, (20, 220, 75), -1)
    cv2.circle(layout, (198, 430), 5, (200, 60, 190), -1)
    photo = np.roll(layout, 64, axis=0)
    other = np.flip(layout, axis=1).copy()
    ref = directory / "home-dock.jpg"
    assert cv2.imwrite(str(ref), layout)
    assert cv2.imwrite(str(directory / "app-fotos-library.jpg"), photo)
    assert cv2.imwrite(str(directory / "app-safari.jpg"), other)
    record = {
        "reference": ref.name,
        "sha256": hashlib.sha256(ref.read_bytes()).hexdigest(),
        "center": photo_center,
    }
    manifest = directory / "photos-targets.json"
    manifest.write_text(
        json.dumps({"version": 1, "targets": [record]}), encoding="utf-8"
    )
    rig = Mock()
    rig.require_transforms.return_value = SimpleNamespace(
        pct_to_cam=np.eye(2, 3), cam_size=(240, 480)
    )
    rig.engaged.return_value = nullcontext()
    rig.require_cam.return_value.wait_frames.return_value = True
    rig.require_assistive_touch.return_value.overlaps_at.return_value = False
    return SimpleNamespace(
        layout=layout,
        photo=photo,
        other=other,
        ref=ref,
        manifest=manifest,
        target=record,
        rig=rig,
        execute=Mock(),
    )


def run(phone, *views):
    capture = Mock(side_effect=[SimpleNamespace(frame=view) for view in views])
    return home.open_photos_fast(phone.rig, capture, phone.execute)


def test_opens_exact_enrolled_center_once_and_verifies_after_transition(phone):
    reply = run(
        phone,
        phone.layout,
        phone.layout,
        phone.photo,
        phone.other,
        phone.photo,
        phone.photo,
    )
    assert reply["status"] == "done" and reply["moved"]
    assert reply["confirmed_monotonic_ns"] > 0
    x, y = phone.target["center"]
    phone.execute.assert_called_once_with(home.Tap([x, y, x, y]))
    assert phone.rig.require_cam.return_value.wait_frames.call_count == 6


def test_already_in_photos_requires_two_views(phone):
    reply = run(phone, phone.photo, phone.photo)
    assert reply["status"] == "done" and not reply["moved"]
    assert reply["confirmed_monotonic_ns"] > 0
    assert run(phone, phone.photo, phone.other)["status"] == "unknown"
    phone.execute.assert_not_called()


def test_another_registered_app_cannot_complete_photos(phone):
    reply = run(phone, phone.other)
    assert reply["status"] == "unknown" and not reply["moved"]
    phone.execute.assert_not_called()


def test_icon_must_still_match_on_second_frame(phone, monkeypatch):
    # Isolate the local icon guard even if a full-screen matcher accepts.
    monkeypatch.setattr(home, "matches_home", lambda *_: True)
    changed = phone.layout.copy()
    cv2.rectangle(changed, (183, 422), (209, 448), (30, 40, 170), -1)
    reply = run(phone, phone.layout, changed)
    assert reply["status"] == "unknown" and not reply["moved"]
    phone.execute.assert_not_called()


def test_modified_reference_invalidates_its_tap_even_if_home_looks_right(phone):
    phone.ref.write_bytes(phone.ref.read_bytes() + b"replaced reference")
    reply = run(phone, phone.layout)
    assert reply["status"] == "unavailable"
    phone.execute.assert_not_called()


def test_conflicting_certified_centers_cancel_before_tap(phone):
    other = dict(phone.target, center=[96 / 240, 435 / 480])
    phone.manifest.write_text(
        json.dumps({"version": 1, "targets": [phone.target, other]}), encoding="utf-8"
    )
    assert run(phone, phone.layout)["status"] == "unknown"
    phone.execute.assert_not_called()


def test_assistive_touch_blocks_a_matching_icon(phone):
    phone.rig.require_assistive_touch.return_value.overlaps_at.return_value = True
    reply = run(phone, phone.layout, phone.layout)
    assert reply["status"] == "unknown" and not reply["moved"]
    phone.execute.assert_not_called()


def test_ambiguous_hardware_error_preserves_attempt_without_retry(phone):
    phone.execute.side_effect = OSError("lost acknowledgment after touching glass")
    reply = run(phone, phone.layout, phone.layout)
    assert reply["status"] == "unknown" and reply["moved"]
    assert "confirmed_monotonic_ns" not in reply
    assert phone.execute.call_count == 1


def test_one_photos_view_followed_by_menu_never_finishes_or_retries(phone, monkeypatch):
    ticks = iter([0, 0.1, 0.2, 0.3, 0.4, 3.5, 3.6])
    monkeypatch.setattr(home, "time", SimpleNamespace(monotonic=lambda: next(ticks)))
    reply = run(phone, phone.layout, phone.layout, phone.photo, phone.other)
    assert reply["status"] == "unknown" and reply["moved"]
    assert "view_jpeg" in reply and "confirmed_monotonic_ns" not in reply
    assert phone.execute.call_count == 1


def test_origin_required_and_stalled_camera_never_taps(phone):
    phone.rig.origin_pinned = False
    with pytest.raises(RuntimeError, match="calibrated"):
        run(phone)
    phone.rig.origin_pinned = True
    phone.rig.require_cam.return_value.wait_frames.return_value = False
    assert run(phone)["status"] == "unknown"
    phone.execute.assert_not_called()


def test_version_one_photos_center_is_projected_from_its_raw_reference(phone):
    # This tilt keeps the enclosing crop at exactly (0, 0, 240, 480).
    phone.rig.require_transforms.return_value.pct_to_cam = np.array(
        [[0.8, 0.2, 0], [0, 1, 0]]
    )
    reply = run(phone, phone.layout, phone.layout, phone.photo, phone.photo)
    assert reply["status"] == "done"
    crop_x, y = phone.target["center"]
    glass_x = (crop_x - 0.2 * y) / 0.8
    box = phone.execute.call_args.args[0].bbox
    assert box == pytest.approx([glass_x, y, glass_x, y])
    guarded = phone.rig.require_assistive_touch.return_value.overlaps_at.call_args.args
    assert guarded == pytest.approx((glass_x, y))


def test_current_home_memory_taps_photos_in_glass_space_and_checks_result(
    phone, monkeypatch
):
    current = np.roll(phone.layout, 90, axis=1)
    memory = Mock()
    memory.matches.side_effect = lambda frame: frame is current
    box = (0.83, 0.91, 0.86, 0.94)
    memory.icon_box.return_value = box
    monkeypatch.setattr(home, "load_shortcut_memory", lambda: memory)
    assert run(phone, phone.layout)["status"] == "unknown"
    phone.execute.assert_not_called()
    assert run(phone, current, current, phone.photo, phone.photo)["status"] == "done"
    memory.icon_box.assert_called_with("Photos")
    phone.rig.require_transforms.assert_not_called()
    phone.execute.assert_called_once_with(home.Tap(list(box)))
