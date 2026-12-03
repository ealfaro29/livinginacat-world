import json

import pytest
from board_phone import shortcut_grid_image
from test_instagram_navigation import (
    COMPACT_CANCEL,
    COMPACT_DONE,
    COMPACT_KEYS,
    COMPACT_MENU,
    COMPACT_QUESTION,
    COMPACT_TEXT,
    PROFILE_ROWS,
    USER,
    InstagramPhone,
    layout_row,
    run,
)

from entity.entity import action_memory, shortcut_memory
from entity.entity import profile_input_memory as memory


@pytest.fixture
def calibration(tmp_path, monkeypatch):
    directory = tmp_path / "iphone" / "calibration"
    directory.mkdir(parents=True)
    bundle = {
        "cam_size": [500, 1082],
        "pct_to_cam": [[1, 0, 0], [0, 1, 0]],
        "screen_dimension": {"width": 390, "height": 844},
    }
    (directory / "bundle.json").write_text(json.dumps(bundle), encoding="utf-8")
    image, _ = shortcut_grid_image()
    shortcut_memory.enroll_native_shortcut_memory(directory, image)
    monkeypatch.setattr(action_memory.paths, "calibration_dir", lambda: directory)
    return directory


def compact_phone(blocks):
    phone = InstagramPhone(blocks)
    phone.recorded_rows.update(
        empty=[
            *COMPACT_QUESTION,
            COMPACT_TEXT,
            COMPACT_CANCEL,
            COMPACT_DONE,
            *COMPACT_KEYS,
        ],
        menu=[
            *COMPACT_QUESTION,
            COMPACT_TEXT,
            *COMPACT_MENU,
            COMPACT_DONE,
            *COMPACT_KEYS,
        ],
        populated=[
            *COMPACT_QUESTION,
            layout_row(USER, 0.22, 0.211),
            COMPACT_CANCEL,
            COMPACT_DONE,
            *COMPACT_KEYS,
        ],
        profile=PROFILE_ROWS,
    )
    return phone


def test_learns_confirmed_compact_gestures_without_storing_clipboard(
    calibration, observation_blocks
):
    phone = compact_phone(observation_blocks)
    assert run(phone)[0] == "done"
    saved = memory.load_profile_input()
    assert saved.name == action_memory.PROFILEGRAM_INPUT
    assert set(saved.points) == {"field", "paste", "done"}
    for key, expected in [
        ("field", (0.154, 0.213)),
        ("paste", (0.132, 0.264)),
        ("done", (0.715, 0.295)),
    ]:
        assert saved.points[key] == pytest.approx(expected, abs=0.001)
    path = calibration / "action-memory.sqlite3"
    assert path.stat().st_mode & 0o777 == 0o600
    assert USER.encode() not in path.read_bytes()
    assert memory.load_profile_input() == saved
    assert run(compact_phone(observation_blocks))[0] == "done"
    assert not memory.forget_profile_input(saved)
    current = memory.load_profile_input()
    assert current.revision != saved.revision
    assert memory.forget_profile_input(current)
    assert memory.load_profile_input() is None


@pytest.mark.parametrize(
    "fault", ["different_destination", "wrong_handle", "unverified_sheet"]
)
def test_failed_or_model_only_route_never_enrolls(
    calibration, observation_blocks, fault
):
    phone = compact_phone(observation_blocks)
    if fault == "different_destination":
        phone.recorded_rows["profile"] = [
            layout_row("another", 0.36, 0.085),
            *PROFILE_ROWS[1:],
        ]
    elif fault == "wrong_handle":
        phone.recorded_rows["populated"][3] = layout_row("another", 0.22, 0.211)
    else:
        phone = InstagramPhone(observation_blocks)
    run(phone)
    assert memory.load_profile_input() is None
    assert not (calibration / "action-memory.sqlite3").exists()


def test_history_bound_to_screen_and_native_layout_not_optics(
    calibration, observation_blocks
):
    assert run(compact_phone(observation_blocks))[0] == "done"
    saved = memory.load_profile_input()
    assert saved
    bundle_path = calibration / "bundle.json"
    bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    bundle.update(
        pct_to_cam=[[0.9, 0, 0.03], [0, 0.9, 0.03]],
        pct_to_grbl=[[60, 0, 10], [0, -70, -5]],
    )
    bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
    assert memory.load_profile_input() == saved
    d = bundle["screen_dimension"]
    d["width"] = 320
    bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
    assert memory.load_profile_input() is None
    d["width"] = 390
    bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
    image, _ = shortcut_grid_image()
    image[250:270, 100:170] = 0
    shortcut_memory.enroll_native_shortcut_memory(calibration, image)
    assert memory.load_profile_input() is None


@pytest.mark.parametrize(
    "fault",
    ["stale", "duplicate", "wrong_contact", "warned", "partial", "layout_changed"],
)
def test_training_rejects_incomplete_or_mismatched_evidence(
    calibration, observation_blocks, fault
):
    from dataclasses import replace

    from entity.entity.instagram_navigation import _native_prompt, _row
    from entity.entity.safari_navigation import observation

    phone = compact_phone(observation_blocks)
    training = memory.ProfileInputLearning()
    for page, stage, key in [
        ("empty", "empty", "field_id"),
        ("menu", "menu", "control_id"),
        ("populated", "filled", "control_id"),
    ]:
        phone.index = phone.route.index(page)
        view = observation(phone.view())
        row = _row(view, _native_prompt(view, stage, USER), key)
        box = row.bbox
        if stage == "menu":
            if fault == "stale":
                view = replace(view, observed_after=view.observed_after - 46)
            elif fault == "duplicate":
                view = replace(view, observed_after=training.last_observed)
            elif fault == "wrong_contact":
                box = (0.65, 0.27, 0.82, 0.315)
            elif fault == "warned":
                view = replace(view, quality_warning="glare")
            elif fault == "partial":
                continue
        training.observe(stage, view, box, USER)
    if fault == "layout_changed":
        image, _ = shortcut_grid_image()
        image[250:270, 100:170] = 0
        shortcut_memory.enroll_native_shortcut_memory(calibration, image)
    phone.index = phone.route.index("profile")
    assert training.finish(phone.view(), USER) is None
    assert memory.load_profile_input() is None


def test_historical_seed_cannot_overwrite_concurrent_training(
    calibration, observation_blocks
):
    assert run(compact_phone(observation_blocks))[0] == "done"
    saved = memory.load_profile_input()
    assert (
        action_memory.remember_action(
            action_memory.PROFILEGRAM_INPUT,
            saved.points,
            calibration,
            only_if_missing=True,
        )
        is None
    )
    assert memory.load_profile_input() == saved
