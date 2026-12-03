from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from entity.entity import home


@pytest.fixture
def setup_home(monkeypatch):
    rig = Mock()
    rig.engaged.return_value = nullcontext()
    rig.require_cam.return_value.wait_frames.return_value = True
    monkeypatch.setattr(home, "_references", lambda _, pattern: [pattern[:4]])
    monkeypatch.setattr(home, "matches_home", lambda frame, ref: frame == ref)
    monkeypatch.setattr(home, "matches_app_reference", lambda frame, ref: frame == ref)
    monkeypatch.setattr(home, "resize_to_max_edge", lambda frame, size: frame)
    monkeypatch.setattr(home, "encode_jpeg", lambda frame, quality: b"JPEG")
    return rig, Mock()


def frames(*images):
    return Mock(side_effect=[SimpleNamespace(frame=image) for image in images])


@pytest.mark.parametrize(
    "first,second,status",
    [
        ("home", "home", "done"),
        ("home", "unknown", "unknown"),
        ("app-", "unknown", "unknown"),
        ("app-", "home", "unknown"),
        ("dialog", "dialog", "unknown"),
    ],
)
def test_only_a_confirmed_app_permits_motion(setup_home, first, second, status):
    rig, execute = setup_home
    response = home.return_home(rig, frames(first, second), execute)
    assert response["status"] == status
    assert ("view_jpeg" in response) == (status == "unknown")
    assert not response["moved"]
    execute.assert_not_called()


def test_gesture_once_and_two_fresh_home_frames(setup_home):
    rig, execute = setup_home
    capture = frames("app-", "app-", "loading", "home", "loading", "home", "home")
    response = home.return_home(rig, capture, execute)
    assert response["status"] == "done" and response["moved"]
    execute.assert_called_once_with(home.HOME_SCREEN[0])
    assert capture.call_count == 7


@pytest.mark.parametrize(
    "screen,expected", [("home", "done"), ("app-", "unknown"), ("dialog", "unknown")]
)
def test_passive_confirmation_never_parks_or_gestures(setup_home, screen, expected):
    rig, execute = setup_home
    rig.locked.return_value = nullcontext()
    result = home.return_home(rig, frames(screen, screen), execute, observe_only=True)
    assert result["status"] == expected and result["moved"] is False
    rig.locked.assert_called_once()
    rig.engaged.assert_not_called()
    rig.park.assert_not_called()
    execute.assert_not_called()


def test_stalled_camera_before_gesture_never_moves(setup_home):
    rig, execute = setup_home
    rig.require_cam.return_value.wait_frames.return_value = False
    capture = Mock()
    response = home.return_home(rig, capture, execute)
    assert response["status"] == "unknown" and not response["moved"]
    assert "view_jpeg" not in response
    capture.assert_not_called()
    execute.assert_not_called()


def test_saved_single_home_supersedes_old_home_refs_and_still_closes_from_app(
    setup_home, monkeypatch
):
    rig, execute = setup_home
    memory = Mock()
    memory.matches.side_effect = lambda image: image == "new_grid"
    monkeypatch.setattr(home, "load_shortcut_memory", lambda: memory)
    assert home.return_home(rig, frames("home"), execute)["status"] == "unknown"
    ready = home.return_home(rig, frames("new_grid", "new_grid"), execute)
    assert ready["status"] == "done" and not ready["moved"]
    execute.assert_not_called()
    closed = home.return_home(
        rig, frames("app-", "app-", "new_grid", "new_grid"), execute
    )
    assert closed["status"] == "done" and closed["moved"]
    execute.assert_called_once_with(home.HOME_SCREEN[0])


@pytest.mark.parametrize("case", ["changed", "lost", "stale_sample", "stale_proof", "camera_stalled"])
def test_profile_close_does_not_replay_uncertain_swipe(setup_home, monkeypatch, case):
    import time

    rig, execute = setup_home
    rig.locked.return_value = nullcontext()
    rig.require_cam.return_value.wait_frames.return_value = case != "camera_stalled"
    now = time.time()
    proof_at = now - (22 if case == "stale_proof" else 8)
    fresh = SimpleNamespace(
        frame="menu" if case == "changed" else "profile", published_at=now - (2 if case == "stale_sample" else 0)
    )
    if case == "lost":
        execute.side_effect = OSError("ack lost after contact")

    def call():
        return home._close_verified_profile(
            rig, Mock(return_value=fresh), execute, Mock(), (proof_at, "profile"), time.monotonic()
        )

    if case == "lost":
        with pytest.raises(OSError, match="ack lost"):
            call()
        execute.assert_called_once_with(home.HOME_SCREEN[0])
        rig.park.assert_called_once_with()
    else:
        assert call() is None
        execute.assert_not_called()
        rig.park.assert_not_called()


def test_profile_close_repeated_camera_buffer_cannot_confirm_home(setup_home, monkeypatch):
    import time

    rig, execute = setup_home
    rig.locked.return_value = nullcontext()
    t = time.time()
    monkeypatch.setattr(home.time, "time", Mock(return_value=t + 0.9))
    monotonic_calls = iter([0, 0.1, 0.2, 0.3, 3.0, 3.0])
    monkeypatch.setattr(home.time, "monotonic", lambda: next(monotonic_calls))
    # Even the same well-recognized Home JPEG delivered repeatedly is stale.
    capture = Mock(side_effect=[
        SimpleNamespace(frame="profile", published_at=t),
        *[SimpleNamespace(frame="home", published_at=t)] * 3,
    ])
    memory = Mock()
    memory.matches.side_effect = lambda image: image == "home"
    report = home._close_verified_profile(rig, capture, execute, memory, (t - 1, "profile"), 0)
    assert (report["status"], report["moved"]) == ("unknown", True)
    execute.assert_called_once_with(home.HOME_SCREEN[0])


def test_profile_close_uses_glass_proof_then_saved_home_templates(setup_home):
    import time

    rig, execute = setup_home
    rig.locked.return_value = nullcontext()
    rig.require_cam.return_value.wait_frames.return_value = True
    stamp = time.time() - 2
    glass = Mock(side_effect=lambda: SimpleNamespace(frame="glass profile", published_at=time.time()))
    crop = Mock(side_effect=lambda: SimpleNamespace(frame="optical Home", published_at=time.time()))
    memory = Mock()
    memory.matches.side_effect = lambda frame: frame == "optical Home"
    report = home._close_verified_profile(
        rig, crop, execute, memory, (stamp, "glass profile"), time.monotonic(),
        capture_glass=glass,
    )
    assert report["status"] == "done" and report["moved"]
    glass.assert_called_once_with()
    assert crop.call_count == 2
    execute.assert_called_once_with(home.HOME_SCREEN[0])
    rig.park.assert_called_once_with()
