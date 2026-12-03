"""Only the native Instagram Dock icon and its verified quick action may receive contact."""

import asyncio
import base64
import json
import time
from types import SimpleNamespace as NS

import cv2
import numpy as np
import pytest

from entity.common import paths
from entity.common.bbox import center_of
from entity.common.listing import Element, format_elements
from entity.contract.observation import OBSERVATION_META, view_metadata
from entity.entity.action_memory import INSTAGRAM_NEW_POST, load_action, remember_action
from entity.entity.execution_control import TaskStopped
from entity.entity.instagram_composer import (
    REPLAY_TOOL,
    open_instagram_composer,
    verify_instagram_composer,
)

TOOLS = {"peek", "home_screen", "long_press", "tap"}
MENU = [("New post", (0.16, 0.56, 0.34, 0.59)), ("Camera", (0.16, 0.63, 0.33, 0.66))]
ES_MENU = [("Nueva publicación", MENU[0][1]), ("Cámara", MENU[1][1])]
PICKER = [("New post", (0.34, 0.06, 0.66, 0.10)), ("Recents", (0.10, 0.54, 0.36, 0.58))]
EMPTY_PICKER = [
    ("Nueva publicación", PICKER[0][1]),
    ("Sin fotos ni videos", (0.22, 0.56, 0.79, 0.60)),
]


class Phone:
    def __init__(self, screens, *, rows=None, dock=True, lost=None, replay=None):
        self.screens = screens
        self.rows = {"instagram_menu": MENU, "picker": PICKER, **(rows or {})}
        self.dock = dock
        self.index = 0
        self.calls = []
        self.closed = False
        self.lost = lost
        self.replay = (
            replay if replay is not None else {"status": "executed", "moved": True}
        )
        self.inspections = []
        self.stop = False

    def capture(self):
        state = self.screens[self.index]
        entries = [
            Element(i, "text", label, box, 0.95)
            for i, (label, box) in enumerate(self.rows.get(state, []))
        ]
        listing = format_elements(entries)
        image = np.full((600, 300, 3), 36, np.uint8)
        if state == "home":
            # Same page can show a lilac Instagram profile shortcut outside the Dock.
            cv2.rectangle(image, (150, 280), (204, 334), (210, 105, 170), -1)
            if self.dock:
                cv2.rectangle(image, (30, 525), (84, 553), (180, 22, 245), -1)
                cv2.rectangle(image, (30, 553), (84, 579), (10, 118, 236), -1)
                cv2.circle(image, (57, 550), 12, (230, 230, 230), 3)
        ok, encoded = cv2.imencode(".jpg", image)
        assert ok
        jpeg = encoded.tobytes()
        metadata = view_metadata(
            jpeg, listing, source="camera", observed_after=time.time()
        )
        return NS(
            is_error=False,
            content=[
                NS(
                    type="image",
                    mime_type="image/jpeg",
                    data=base64.b64encode(jpeg).decode(),
                    meta={OBSERVATION_META: metadata},
                ),
                NS(type="text", text=listing),
            ],
        )

    async def call(self, tool, args):
        self.calls.append((tool, args))
        if self.stop:
            raise TaskStopped()
        if tool == REPLAY_TOOL and self.replay.get("moved") is False:
            return NS(is_error=False, structured_content=self.replay)
        if tool != "peek" and self.index + 1 < len(self.screens):
            self.index += 1
        if tool == self.lost:
            raise OSError("lost contact reply")
        if tool == REPLAY_TOOL:
            return NS(is_error=False, structured_content=self.replay)
        return self.capture()

    async def generate_structured(self, messages, spec, **options):
        self.inspections.append(self.screens[self.index])
        return NS(value=self.screens[self.index])

    async def aclose(self):
        self.closed = True

    def run(self, lang="es", tools=TOOLS):
        return asyncio.run(
            open_instagram_composer(lang, tools, self.call, lambda: self)
        )

    @property
    def gestures(self):
        return [name for name, _ in self.calls if name != "peek"]


@pytest.mark.parametrize(
    ("lang", "rows"),
    [
        ("en", {}),
        ("es", {"instagram_menu": ES_MENU, "picker": EMPTY_PICKER}),
    ],
)
def test_open_from_foreground_and_leave_picker_visible(lang, rows):
    phone = Phone(["foreground", "home", "instagram_menu", "picker"], rows=rows)
    outcome, _ = phone.run(lang)
    assert outcome == "done" and phone.closed
    assert phone.gestures == ["home_screen", "long_press", "tap"]
    touches = {n: a["bbox"] for n, a in phone.calls if n in {"long_press", "tap"}}
    assert center_of(touches["long_press"]) == pytest.approx((0.19, 0.92), abs=0.015)
    assert touches["tap"] == list(MENU[0][1])


def test_reentry_from_visible_picker_and_read_only_closure_are_passive():
    phone = Phone(["picker"])
    assert phone.run()[0] == "done"
    assert asyncio.run(verify_instagram_composer(phone.call, lambda: phone))
    assert phone.gestures == []


@pytest.mark.parametrize(
    "rows",
    [
        [("New post", MENU[0][1])],
        [*MENU, ("New post", (0.62, 0.25, 0.89, 0.28))],
        [MENU[0], ("Camera", (0.72, 0.23, 0.9, 0.26))],
        [("New story", MENU[0][1]), MENU[1]],
    ],
)
def test_rejects_menu_with_ambiguous_or_absent_post(rows):
    phone = Phone(["home", "instagram_menu"], rows={"instagram_menu": rows})
    assert phone.run()[0] == "failed"
    assert phone.gestures == ["long_press"]


def test_missing_gradient_dock_icon_and_blocked_frames_receive_no_contact():
    for phone in (Phone(["home"], dock=False), Phone(["blocked"])):
        assert phone.run()[0] == "failed"
        assert phone.gestures == []


def test_failed_transition_does_not_repeat_a_touch_or_claim_success():
    phone = Phone(["home", "instagram_menu", "foreground"])
    assert phone.run()[0] == "failed" and phone.gestures == ["long_press", "tap"]
    assert len(phone.calls) <= 6


def test_picker_classification_needs_visible_native_picker_markers():
    phone = Phone(
        ["picker"],
        rows={"picker": [("New post", PICKER[0][1]), ("Share", PICKER[1][1])]},
    )
    assert not asyncio.run(verify_instagram_composer(phone.call, lambda: phone))
    assert phone.gestures == []


def test_context_menu_already_open_and_lost_reply_never_replays():
    phone = Phone(["instagram_menu", "picker"])
    assert phone.run()[0] == "done" and phone.gestures == ["tap"]
    phone = Phone(["home", "instagram_menu"], lost="long_press")
    assert phone.run()[0] == "failed" and phone.gestures == ["long_press"]


def test_stop_propagates_and_closes_provider():
    phone = Phone(["home"])
    phone.stop = True
    with pytest.raises(TaskStopped):
        phone.run()
    assert phone.closed and phone.gestures == []


MEMORY_TOOLS = TOOLS | {REPLAY_TOOL}


@pytest.fixture
def profile(monkeypatch, tmp_path):
    directory = tmp_path / "iphone" / "calibration"
    directory.mkdir(parents=True)
    (directory / "bundle.json").write_text(
        json.dumps({"screen_dimension": {"width": 390, "height": 844}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(paths, "calibration_dir", lambda: directory)
    return directory


@pytest.fixture
def saved(profile):
    memory = remember_action(
        INSTAGRAM_NEW_POST, {"instagram_dock": (0.19, 0.92), "new_post": (0.25, 0.575)}
    )
    assert memory is not None
    return memory


def test_learns_on_confirmed_pair_then_replays_with_only_home_and_picker_inspections(
    profile,
):
    first = Phone(["home", "instagram_menu", "picker"])
    assert first.run(tools=MEMORY_TOOLS)[0] == "done"
    assert first.gestures == ["long_press", "tap"]
    learned = load_action(INSTAGRAM_NEW_POST)
    assert learned is not None
    for label, gesture in (("instagram_dock", "long_press"), ("new_post", "tap")):
        box = next(args["bbox"] for name, args in first.calls if name == gesture)
        assert learned.points[label] == center_of(box)
    again = Phone(["home", "picker"])
    assert again.run(tools=MEMORY_TOOLS)[0] == "done"
    assert [name for name, _ in again.calls] == ["peek", REPLAY_TOOL, "peek"]
    assert again.inspections == ["home", "picker"]
    assert again.calls[1][1]["revision"] == learned.revision
    assert 0 <= time.time() - again.calls[1][1]["home_observed_after"] < 5
    assert load_action(INSTAGRAM_NEW_POST).revision == learned.revision


@pytest.mark.parametrize("change", ["active_profile", "display_size"])
def test_profile_and_display_are_pinned_before_inspecting_home(
    profile, monkeypatch, change
):
    other = profile.parent.parent / "second-phone" / "calibration"
    other.mkdir(parents=True)
    (other / "bundle.json").write_bytes((profile / "bundle.json").read_bytes())
    active = profile.parent.parent / "active-profile"
    active.symlink_to(profile.parent, target_is_directory=True)
    monkeypatch.setattr(paths, "calibration_dir", lambda: active / "calibration")
    phone = Phone(["home", "instagram_menu", "picker"])
    normal_call = phone.call

    async def switch_during_observation(tool, args):
        result = await normal_call(tool, args)
        if change == "active_profile" and tool == "peek":
            active.unlink()
            active.symlink_to(other.parent, target_is_directory=True)
        if change == "display_size" and tool == "tap":
            (profile / "bundle.json").write_text(
                json.dumps({"screen_dimension": {"width": 375, "height": 812}}),
                encoding="utf-8",
            )
        return result

    phone.call = switch_during_observation
    assert phone.run(tools=MEMORY_TOOLS)[0] == "done"
    assert phone.gestures == ["long_press", "tap"]
    assert not (profile / "action-memory.sqlite3").exists()
    assert not (other / "action-memory.sqlite3").exists()


@pytest.mark.parametrize(
    ("screens", "gestures", "outcome"),
    [
        (["picker"], [], "done"),
        (["instagram_menu", "picker"], ["tap"], "done"),
        (["home", "picker"], ["long_press"], "done"),
        (["home", "instagram_menu", "blocked"], ["long_press", "tap"], "failed"),
        (["blocked"], [], "failed"),
    ],
)
def test_partial_sequences_never_teach_coordinates(profile, screens, gestures, outcome):
    phone = Phone(screens)
    assert phone.run(tools=MEMORY_TOOLS)[0] == outcome
    assert phone.gestures == gestures
    assert load_action(INSTAGRAM_NEW_POST) is None


@pytest.mark.parametrize(
    ("report", "lost"),
    [
        ({"status": "executed", "moved": True}, None),
        ({"status": "uncertain", "moved": True}, None),
        ({"status": "unavailable", "moved": True}, None),
        ({}, None),
        ({"status": "executed", "moved": True}, REPLAY_TOOL),
    ],
)
def test_unconfirmed_pair_retires_record_without_repeating_gestures(
    saved, report, lost
):
    phone = Phone(["home", "blocked"], replay=report, lost=lost)
    assert phone.run(tools=MEMORY_TOOLS)[0] == "failed"
    assert phone.gestures == [REPLAY_TOOL]
    assert load_action(INSTAGRAM_NEW_POST) is None


def test_no_motion_receipt_can_relearn_after_another_fresh_home_check(saved):
    phone = Phone(
        ["home", "instagram_menu", "picker"],
        replay={"status": "unavailable", "moved": False},
    )
    assert phone.run(tools=MEMORY_TOOLS)[0] == "done"
    assert phone.inspections == ["home", "home", "instagram_menu", "picker"]
    assert phone.gestures == [REPLAY_TOOL, "long_press", "tap"]
    assert load_action(INSTAGRAM_NEW_POST).revision != saved.revision


def test_moved_dock_relearns_both_locations_instead_of_replaying_old_pair(profile):
    old = remember_action(
        INSTAGRAM_NEW_POST, {"instagram_dock": (0.70, 0.92), "new_post": (0.64, 0.60)}
    )
    assert old is not None
    phone = Phone(["home", "instagram_menu", "picker"])
    assert phone.run(tools=MEMORY_TOOLS)[0] == "done"
    assert phone.gestures == ["long_press", "tap"]
    current = load_action(INSTAGRAM_NEW_POST)
    assert current.revision != old.revision
    assert current.points["instagram_dock"] == pytest.approx((0.19, 0.92), abs=0.015)
    assert current.points["new_post"] == center_of(MENU[0][1])


@pytest.mark.parametrize(
    ("phone", "outcome"),
    [
        (Phone(["picker"]), "done"),
        (Phone(["blocked"]), "failed"),
        (Phone(["home"], dock=False), "failed"),
    ],
)
def test_saved_coordinates_require_clear_home_and_preserve_open_picker(
    saved, phone, outcome
):
    assert phone.run(tools=MEMORY_TOOLS)[0] == outcome
    assert phone.gestures == []
    assert load_action(INSTAGRAM_NEW_POST).revision == saved.revision


@pytest.mark.parametrize("instagram_visible", [True, False])
def test_dark_dock_theme_recognizes_instagram_outline_only_in_first_slot(
    instagram_visible,
):
    from entity.entity.instagram_composer import _dock_candidate

    image = np.full((520, 240, 3), (80, 148, 164), np.uint8)
    for x in (36, 202):
        cv2.rectangle(image, (x - 19, 465), (x + 19, 503), (30, 30, 30), -1)
        if x == 36 and not instagram_visible:
            continue
        cv2.ellipse(image, (x, 484), (12, 12), 0, 180, 360, (198, 18, 196), 4)
        cv2.ellipse(image, (x, 484), (12, 12), 0, 0, 180, (12, 121, 230), 4)
    view = NS(frame=NS(data=cv2.imencode(".jpg", image)[1].tobytes()))
    found = _dock_candidate(view)
    if instagram_visible:
        assert center_of(found) == pytest.approx((36 / 240, 484 / 520), abs=0.015)
    else:
        assert found is None
