from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from entity.entity import home


@pytest.fixture
def phone(monkeypatch):
    rig = Mock(ready=True, origin_pinned=True)
    rig.calibration.precision_verified = True
    rig.locked.return_value = nullcontext()
    rig.require_cam.return_value.wait_frames.return_value = True
    rig.require_assistive_touch.return_value.overlaps_at.return_value = False
    memory = Mock()
    memory.icon_box.return_value = (0.14, 0.11, 0.17, 0.13)
    memory.matches.return_value = True
    monkeypatch.setattr(home, "load_shortcut_memory", lambda: memory)
    clock = Mock(return_value=102)
    monkeypatch.setattr(home.time, "time", clock)
    sample = SimpleNamespace(frame=object(), published_at=101.5)
    capture = Mock(return_value=sample)
    press = Mock()
    return SimpleNamespace(
        rig=rig,
        memory=memory,
        clock=clock,
        press=press,
        sample=sample,
        run=lambda: home.tap_home_shortcut(rig, capture, press, "Clipboard"),
    )


def test_tap_uses_enrolled_box_once_and_parks(phone):
    assert phone.run() == {"status": "tapped", "moved": True}
    phone.memory.icon_box.assert_called_once_with("Clipboard")
    phone.memory.matches.assert_called_once_with(phone.sample.frame)
    phone.press.assert_called_once_with([0.14, 0.11, 0.17, 0.13], "home_shortcut_tap")
    phone.rig.begin_motion_locked.assert_called_once()
    phone.rig.park.assert_called_once()


@pytest.mark.parametrize(
    "condition,expected",
    [
        ("wrong_page", "wrong_page"),
        ("camera", "unavailable"),
        ("memory", "unavailable"),
        ("uncalibrated", "unavailable"),
        ("stale", "wrong_page"),
        ("occluded", "occluded"),
    ],
)
def test_unusable_map_or_frame_leaves_carriage_still(phone, condition, expected):
    if condition == "wrong_page":
        phone.memory.matches.return_value = False
    elif condition == "camera":
        phone.rig.require_cam.return_value.wait_frames.return_value = False
    elif condition == "memory":
        phone.memory.icon_box.return_value = None
    elif condition == "uncalibrated":
        phone.rig.origin_pinned = False
    elif condition == "stale":
        phone.clock.return_value += 30
    else:
        phone.rig.require_assistive_touch.return_value.overlaps_at.return_value = True
    assert phone.run() == {"status": expected, "moved": False}
    phone.press.assert_not_called()
    phone.rig.begin_motion_locked.assert_not_called()
    phone.rig.park.assert_not_called()


def test_uncertain_contact_is_never_replayed(phone):
    phone.press.side_effect = TimeoutError()
    assert phone.run() == {"status": "uncertain", "moved": True}
    phone.press.assert_called_once()
    phone.rig.park.assert_called_once()
