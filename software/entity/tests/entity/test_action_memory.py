import hashlib
import json
import shutil
import sqlite3
from contextlib import closing

import pytest

from entity.entity import action_memory as memory
from entity.entity.action_memory import INSTAGRAM_NEW_POST

POINTS = {"instagram_dock": (0.82, 0.92), "new_post": (0.62, 0.57)}


def write_bundle(directory, width=390, height=844, **other):
    bundle = {"screen_dimension": {"width": width, "height": height}, **other}
    (directory / "bundle.json").write_text(json.dumps(bundle), encoding="utf-8")


@pytest.fixture
def directory(tmp_path):
    directory = tmp_path / "phone-one" / "calibration"
    directory.mkdir(parents=True)
    write_bundle(directory)
    return directory


def test_private_relative_coordinates_survive_camera_and_arm_recalibration(
    directory, monkeypatch
):
    monkeypatch.setattr(memory.paths, "calibration_dir", lambda: directory)
    path = directory / "action-memory.sqlite3"
    assert memory.load_action(INSTAGRAM_NEW_POST) is None
    assert not path.exists()
    points = {label: list(pair) for label, pair in POINTS.items()}
    saved = memory.remember_action(INSTAGRAM_NEW_POST, points)
    points["instagram_dock"][0] = 0.32
    write_bundle(
        directory,
        pct_to_cam=[[0.84, 0.0, 0.12], [0.0, 0.70, 0.08]],
        pct_to_grbl=[[60, 0, 10], [0, -70, -5]],
    )
    assert path.stat().st_mode & 0o777 == 0o600
    loaded = memory.load_action(INSTAGRAM_NEW_POST)
    assert loaded == saved and loaded.points == POINTS
    with pytest.raises(TypeError):
        loaded.points["new_post"] = (0.19, 0.64)


def test_memory_follows_real_profile_and_display(directory, tmp_path):
    saved = memory.remember_action(INSTAGRAM_NEW_POST, POINTS, directory)
    link = tmp_path / "active-profile"
    link.symlink_to(directory.parent, target_is_directory=True)
    assert memory.load_action(INSTAGRAM_NEW_POST, link / "calibration") == saved
    clone = tmp_path / "backup" / "phone-one"
    shutil.copytree(directory.parent, clone)
    link.unlink()
    link.symlink_to(clone, target_is_directory=True)
    assert memory.load_action(INSTAGRAM_NEW_POST, link / "calibration") is None
    for width, height in [(393, 852), (844, 390), (False, 844)]:
        write_bundle(directory, width, height)
        assert memory.load_action(INSTAGRAM_NEW_POST, directory) is None
    write_bundle(directory)
    assert memory.load_action(INSTAGRAM_NEW_POST, directory) == saved


@pytest.mark.parametrize(
    "patch",
    [
        {"instagram_dock": (0.82, 0.82)},
        {"new_post": (1.0, 0.56)},
        {"new_post": (0.5, float("nan"))},
        {"instagram_dock": (float("inf"), 0.92)},
        {"new_post": ("0.42", 0.56)},
        {"instagram_dock": (True, 0.92)},
        {"new_post": (0.5,)},
        {"new_post": "ab"},
        {"unknown_button": (0.5, 0.56)},
        {"instagram_dock": (0.8, 0.845), "new_post": (0.7, 0.85)},
    ],
)
def test_invalid_enrollment_preserves_verified_coordinates(directory, patch):
    saved = memory.remember_action(INSTAGRAM_NEW_POST, POINTS, directory)
    assert memory.remember_action(INSTAGRAM_NEW_POST, POINTS | patch, directory) is None
    assert memory.load_action(INSTAGRAM_NEW_POST, directory) == saved


def test_undefined_sequences_partial_maps_and_uncalibrated_phones_do_not_enroll(
    directory,
):
    assert memory.remember_action("arbitrary_sequence", POINTS, directory) is None
    assert (
        memory.remember_action(INSTAGRAM_NEW_POST, {"new_post": (0.5, 0.56)}, directory)
        is None
    )
    (directory / "bundle.json").unlink()
    assert memory.remember_action(INSTAGRAM_NEW_POST, POINTS, directory) is None
    assert not (directory / "action-memory.sqlite3").exists()


def test_stale_replay_failure_cannot_remove_relearned_coordinates(directory):
    old = memory.remember_action(INSTAGRAM_NEW_POST, POINTS, directory)
    relearned = memory.remember_action(INSTAGRAM_NEW_POST, POINTS, directory)
    assert old.revision != relearned.revision
    assert not memory.forget_action(old, directory)
    assert memory.load_action(INSTAGRAM_NEW_POST, directory) == relearned
    assert memory.forget_action(relearned, directory)
    assert memory.load_action(INSTAGRAM_NEW_POST, directory) is None
    assert not memory.forget_action(relearned, directory)


def test_corrupt_or_incompatible_records_fall_back_to_vision(directory):
    memory.remember_action(INSTAGRAM_NEW_POST, POINTS, directory)
    path = directory / "action-memory.sqlite3"
    with closing(sqlite3.connect(path)) as db:
        original = db.execute("SELECT payload FROM actions").fetchone()[0]
        for patch in [
            {"schema": 2},
            {"schema": True},
            {"points": {}},
            {"points": POINTS | {"instagram_dock": [0.25, 0.30]}},
        ]:
            raw = json.dumps(json.loads(original) | patch).encode()
            with db:
                db.execute(
                    "UPDATE actions SET payload=?, sha256=?",
                    (raw, hashlib.sha256(raw).hexdigest()),
                )
            assert memory.load_action(INSTAGRAM_NEW_POST, directory) is None
        with db:
            db.execute("UPDATE actions SET payload=?", (original,))
        assert memory.load_action(INSTAGRAM_NEW_POST, directory) is None
    path.write_bytes(b"broken database")
    assert memory.load_action(INSTAGRAM_NEW_POST, directory) is None
