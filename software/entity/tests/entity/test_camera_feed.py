import io
import os
import runpy
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import pytest
from PIL import Image
from starlette.testclient import TestClient

from entity.common import paths
from entity.core.server.app import build_server
from entity.core.server.planes import build_control_app
from entity.entity import camera_feed
from entity.entity.camera_feed import FEED_PATH, CameraFeed


@pytest.fixture
def feed(tmp_path):
    return CameraFeed(tmp_path / "active profile & test" / "camera-feed.sqlite3")


def jpeg(color):
    with io.BytesIO() as buffer:
        Image.new("RGB", (8, 8), color).save(buffer, "JPEG")
        return buffer.getvalue()


def test_idle_persists_one_photo_across_concurrent_updates_and_restart(feed):
    image = jpeg("teal")
    with ThreadPoolExecutor(max_workers=5) as workers:
        ids = list(workers.map(lambda _: feed.ensure_idle(started_at=10), range(10)))
        results = list(
            workers.map(lambda i: feed.set_image(i, image, captured_at=12), ids)
        )
    assert len(set(ids)) == results.count(True) == 1
    assert feed.latest_image_at(ids[0]) == 12
    restored = CameraFeed(feed.path)
    restored.recover(ended_at=20)
    assert restored.ensure_idle(started_at=30) == ids[0]
    assert not restored.set_image(ids[0], jpeg("blue"), captured_at=32)
    (entry,) = restored.snapshot()["entries"]
    assert (entry["started_at"], entry["ended_at"], entry["captured_at"]) == (
        10,
        None,
        12,
    )
    assert entry["image_url"] == f"{FEED_PATH}/{ids[0]}.jpg"
    assert restored.image(ids[0]) == image
    if os.name != "nt":
        assert feed.path.stat().st_mode & 0o777 == 0o600


def test_observations_share_action_and_times_but_keep_individual_photos(feed):
    first, second = jpeg("red"), jpeg("blue")
    idle = feed.ensure_idle(started_at=1)
    assert not feed.set_image(idle, first, captured_at=0)
    action = feed.start_action("Abrir Fotos", "home", task_id=7, started_at=5)
    assert not feed.set_image(idle, first, captured_at=5.5)
    # An action that has yet to take a photo and a closed, never-photographed
    # idle interval are not snapshots.
    assert feed.snapshot()["entries"] == []
    assert feed.set_image(action, first, captured_at=6)
    assert not feed.set_image(action, first, captured_at=6)
    assert feed.set_image(action, first, captured_at=7)
    feed.finish_action(action, ended_at=9)
    assert feed.set_image(action, second, captured_at=8)  # delayed delivery
    assert not feed.set_image(action, jpeg("green"), captured_at=12)
    feed.finish_action(action, ended_at=20)
    latest, repeated, earlier = feed.snapshot()["entries"]
    assert [latest["captured_at"], repeated["captured_at"], earlier["captured_at"]] == [
        8,
        7,
        6,
    ]
    assert latest["id"] != earlier["id"] == action
    assert feed.image(latest["id"]) == second
    assert feed.image(earlier["id"]) == first
    assert feed.image(repeated["id"]) == first
    for row in (latest, repeated, earlier):
        assert row["action_id"] == action
        assert (row["task_id"], row["task_title"], row["action"]) == (
            7,
            "Abrir Fotos",
            "home",
        )
        assert (row["started_at"], row["ended_at"]) == (5, 9)
    new_idle = feed.ensure_idle(started_at=10)
    assert new_idle != idle
    assert feed.snapshot()["entries"][0]["id"] == new_idle


def test_legacy_idle_photo_keeps_its_url_and_new_observations_survive_reopening(
    tmp_path,
):
    path = tmp_path / "camera-feed.sqlite3"
    image = jpeg("gold")
    # Exact unique key on the initially deployed feed; seed the existing idle photo.
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript(
            """CREATE TABLE periods (id TEXT PRIMARY KEY, kind TEXT NOT NULL, task_id INTEGER,
                task_title TEXT NOT NULL, action TEXT NOT NULL, started_at REAL NOT NULL,
                ended_at REAL);
               CREATE TABLE observations (seq INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL,
                period_id TEXT NOT NULL REFERENCES periods(id) ON DELETE CASCADE,
                captured_at REAL, digest BLOB, jpeg BLOB, UNIQUE(period_id, digest));
               INSERT INTO periods VALUES('old-id','idle',NULL,'','',1,NULL)"""
        )
        db.execute(
            "INSERT INTO observations VALUES(9,'old-id','old-id',2,?,?)",
            (b"old-hash", image),
        )
    feed = CameraFeed(path)
    assert feed.ensure_idle(started_at=3) == "old-id"
    assert not feed.set_image("old-id", image, captured_at=3)
    action = feed.start_action("Home", "peek", task_id=4, started_at=4)
    assert feed.set_image(action, image, captured_at=5)
    assert feed.set_image(action, image, captured_at=6)
    assert not feed.set_image(action, image, captured_at=6)
    restored = CameraFeed(path)
    assert restored.image("old-id") == image
    assert [row["captured_at"] for row in restored.snapshot()["entries"]] == [6, 5, 2]


def test_recovery_closes_unfinished_action_once_and_preserves_valid_jpegs(feed):
    action = feed.start_action("Fotos", "tap", started_at=2)
    assert not feed.set_image(action, b"not a JPEG", captured_at=3)
    huge = b"\xff\xd8" + bytes(camera_feed.MAX_JPEG_BYTES) + b"\xff\xd9"
    assert not feed.set_image(action, huge, captured_at=3)
    assert feed.set_image(action, jpeg("red"), captured_at=3)
    reopened = CameraFeed(feed.path)
    reopened.recover(ended_at=4)
    reopened.recover(ended_at=5)
    assert reopened.snapshot()["entries"][0]["ended_at"] == 4


def test_all_photos_remain_readable_with_stable_pages_during_new_insertions(feed):
    first_idle = feed.ensure_idle(started_at=1)
    first_image = jpeg("white")
    assert feed.set_image(first_idle, first_image, captured_at=2)
    action = feed.start_action("Tarea", "peek", started_at=3)
    samples = [jpeg("red"), jpeg("blue")]
    # Cross the old 120-photo limit. Duplicate timestamps span page boundaries.
    for i in range(125):
        assert feed.set_image(action, samples[i % 2], captured_at=4 + i // 2)
    feed.finish_action(action, ended_at=100)
    pending = feed.ensure_idle(started_at=101)
    restored = CameraFeed(feed.path)
    page1 = restored.snapshot()
    assert len(page1["entries"]) == 61 and len(page1["next_before"]) == 22
    assert page1["entries"][0]["id"] == pending
    assert page1["entries"][0]["image_url"] is None
    # The pending idle acquires a JPEG and a new action publishes another above
    # the cursor. Older pages keep the same membership.
    assert restored.set_image(pending, jpeg("green"), captured_at=102)
    newer = restored.start_action("Otra tarea", "peek", started_at=103)
    assert restored.set_image(newer, jpeg("cyan"), captured_at=104)
    page2 = restored.snapshot(page1["next_before"])
    page3 = restored.snapshot(page2["next_before"])
    assert len(page2["entries"]) == 60 and len(page3["entries"]) == 6
    assert page3["next_before"] is None
    assert page1["entries"][-1]["captured_at"] == page2["entries"][0]["captured_at"]
    seen = page1["entries"][1:] + page2["entries"] + page3["entries"]
    assert len({row["id"] for row in seen}) == 126
    times = [row["captured_at"] for row in seen]
    assert times == sorted(times, reverse=True)
    assert seen[-1]["id"] == first_idle
    assert seen[-2]["id"] == action
    assert restored.image(first_idle) == first_image
    assert restored.image(action) == samples[0]
    assert restored.snapshot()["entries"][0]["id"] == newer


def test_control_routes_read_only_and_absent_from_phone_plane(
    tmp_path, monkeypatch, mocker
):
    monkeypatch.setattr(paths, "HOME", tmp_path)
    monkeypatch.setenv("ENTITY_ON_DEMAND", "1")
    monkeypatch.setattr(camera_feed, "PAGE_SIZE", 1)
    bundle = build_server()
    feed = bundle.entity.camera_feed
    older = feed.start_action("Tarea anterior", "peek", started_at=0)
    assert feed.set_image(older, jpeg("white"), captured_at=0)
    feed.finish_action(older, ended_at=1)
    entry = feed.start_action("Leer la pantalla", "peek", started_at=1)
    image = jpeg("purple")
    feed.set_image(entry, image, captured_at=2)
    unavailable = feed.start_action("Prueba", "tap", started_at=3)
    before = feed.snapshot()["entries"]
    # Even an inaccessible camera / unavailable rig lock cannot affect history.
    acquire_rig = mocker.patch.object(
        bundle.controller.rig, "locked", side_effect=AssertionError
    )
    write = mocker.patch.object(feed, "_write", side_effect=AssertionError)
    url = f"{FEED_PATH}/{entry}.jpg"
    with TestClient(
        build_control_app(bundle.mcp), base_url="http://127.0.0.1"
    ) as client:
        for _ in range(2):
            result = client.get(FEED_PATH)
            assert result.json()["entries"] == before
            previous = client.get(
                FEED_PATH, params={"before": result.json()["next_before"]}
            )
            assert [row["id"] for row in previous.json()["entries"]] == [older]
            assert previous.json()["next_before"] is None
            assert result.headers["cache-control"] == "private, no-store"
            photo = client.get(url)
            assert photo.headers["content-type"] == "image/jpeg"
            assert photo.headers["cache-control"] == "private, no-store"
            assert photo.content == image
        assert client.get(f"{FEED_PATH}/{unavailable}.jpg").status_code == 404
        assert client.get(f"{FEED_PATH}/{'0' * 32}.jpg").status_code == 404
        for invalid in ["", "-", "!", "a" * 1000, "!" * 22, "A" * 22]:
            bad = client.get(FEED_PATH, params={"before": invalid})
            assert bad.status_code == 400 and bad.json() == {"error": "invalid_cursor"}
        assert client.post(FEED_PATH).status_code == 405
        assert client.post(url).status_code == 405
    with TestClient(bundle.phone_app.build()) as phone:
        assert phone.get(FEED_PATH).status_code == phone.get(url).status_code == 404
    acquire_rig.assert_not_called()
    write.assert_not_called()
    target = runpy.run_path(
        str(Path(__file__).resolve().parents[2] / "remote/pi/origin.py")
    )["target"]
    for path in [FEED_PATH, url]:
        assert target(path, "GET") == 8048
        assert target(path, "POST") is None
    assert target(f"{FEED_PATH}/other.jpg", "GET") is None


def test_terminal_profile_uses_only_same_tasks_last_finished_acquisition(tmp_path):
    from entity.entity.camera_feed import CameraFeed

    feed = CameraFeed(tmp_path / "verified.sqlite3")
    pix = b"\xff\xd8pixels\xff\xd9"
    owner = feed.start_action("Perfil", "peek", task_id=1, started_at=1)
    feed.set_image(owner, pix, captured_at=2)
    feed.set_image(owner, pix, captured_at=3)
    assert feed.final_action_image(1, 3) is None
    feed.finish_action(owner, ended_at=4)
    assert feed.final_action_image(1, 3) == pix
    assert feed.final_action_image(1, 2) is None
    assert feed.final_action_image(2, 3) is None
    newer = feed.start_action("Perfil", "tap", task_id=1, started_at=5)
    feed.finish_action(newer, ended_at=6)
    assert feed.final_action_image(1, 3) is None
