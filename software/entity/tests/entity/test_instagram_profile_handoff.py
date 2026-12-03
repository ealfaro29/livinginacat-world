import asyncio
from contextlib import nullcontext
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from entity.core.bridge import BridgeState
from entity.entity import profile_shortcuts as pair
from entity.entity.instagram_navigation import ProfileScreen
from entity.entity.tasks import Tasks


@pytest.fixture
def phone(tmp_path, monkeypatch):
    tasks = Tasks(tmp_path / "tasks.sqlite3")
    task_id = tasks.enqueue("Abre @tbnalfaro en Instagram y síguelo", "test-handoff")[
        "id"
    ]
    asyncio.run(tasks.start(task_id))
    bridge = BridgeState()
    rig = Mock(ready=True, origin_pinned=True)
    rig.calibration.precision_verified = True
    rig.locked.return_value = nullcontext()
    rig.require_assistive_touch.return_value.overlaps_at.return_value = False
    rig.require_bridge.return_value = bridge
    camera = rig.require_cam.return_value
    clock = NS(value=100.0)

    def advance(duration):
        clock.value += duration

    camera.wait_frames.side_effect = lambda n, timeout: advance(0.11) or True
    monkeypatch.setattr(
        pair,
        "time",
        NS(time=lambda: clock.value, monotonic=lambda: clock.value, sleep=advance),
    )
    memory = Mock()
    boxes = {
        "Clipboard": (0.14, 0.11, 0.17, 0.13),
        "ProfileGram": (0.37, 0.45, 0.40, 0.48),
    }
    memory.icon_box.side_effect = boxes.get
    memory.matches.return_value = True
    monkeypatch.setattr(pair, "load_shortcut_memory", lambda: memory)
    capture = Mock(side_effect=lambda: NS(frame=object(), published_at=clock.value))
    visited = []

    def press(box, gesture):
        icon = next(name for name, saved in boxes.items() if list(saved) == box)
        visited.append(icon)
        assert gesture == "home_shortcut_tap"
        if icon == "Clipboard":
            assert bridge.fetch_text() == "tbnalfaro"

    return NS(
        rig=rig,
        bridge=bridge,
        memory=memory,
        camera=camera,
        tasks=tasks,
        task_id=task_id,
        clock=clock,
        capture=capture,
        pressed=visited,
        press=press,
    )


def run(phone, press=None, username="tbnalfaro", ticket=None):
    return pair.open_profile_shortcuts(
        phone.rig, phone.capture, press or phone.press, phone.tasks, username, ticket
    )


def test_pair_binds_fresh_get_and_two_new_home_images_then_parks_once(phone):
    stale = phone.bridge.prepare_shortcut_text(phone.task_id, lambda: "previous")
    assert phone.bridge.fetch_text() == "previous"
    assert run(phone) == {"status": "opened", "moved": True}
    assert phone.pressed == ["Clipboard", "ProfileGram"]
    phone.rig.park.assert_called_once()
    assert phone.capture.call_count >= 3
    assert phone.bridge.shortcut_text_receipt(phone.task_id, stale) == "expired"
    with pytest.raises(ToolError, match="already started"):
        run(phone)
    assert phone.pressed == ["Clipboard", "ProfileGram"]


@pytest.mark.parametrize("case", ["app", "old", "no_origin", "assistive", "wrong_task"])
def test_no_ticket_and_no_motion_before_current_home_and_task(phone, case):
    arg = "tbnalfaro"
    if case == "app":
        phone.memory.matches.return_value = False
    elif case == "old":
        phone.capture.side_effect = lambda: NS(frame=0, published_at=90)
    elif case == "no_origin":
        phone.rig.origin_pinned = False
    elif case == "assistive":
        phone.rig.require_assistive_touch.return_value.overlaps_at.return_value = True
    else:
        arg = "otro"
    assert run(phone, username=arg)["moved"] is False
    assert phone.bridge.fetch_text() is None
    phone.rig.begin_motion_locked.assert_not_called()
    phone.rig.park.assert_not_called()


@pytest.mark.parametrize("case", ["overlay", "same_image", "camera_error"])
def test_receipt_with_hidden_home_parks_and_only_authorizes_profile_recovery(
    phone, case
):
    def press(box, gesture):
        phone.press(box, gesture)
        if case == "overlay":
            phone.memory.matches.return_value = False
        elif case == "same_image":
            # Fresh at GET, but the reader stops publishing after the contact.
            published = phone.clock.value
            phone.capture.side_effect = lambda: NS(frame=0, published_at=published)
        else:
            phone.capture.side_effect = OSError("USB read")

    report = run(phone, press)
    assert report["status"] == "clipboard_ready" and report["moved"]
    assert (
        phone.bridge.shortcut_text_receipt(phone.task_id, report["ticket"]) == "fetched"
    )
    assert phone.bridge.fetch_text() is None
    assert phone.pressed == ["Clipboard"]
    phone.rig.park.assert_called_once()


@pytest.mark.parametrize(
    "change",
    ["missing_get", "pause_resume", "stop", "lost_first", "lost_second", "lost_park"],
)
def test_interrupt_or_lost_contact_never_repeats(phone, change):
    contacts = []

    def press(box, gesture):
        contacts.append(box)
        if change == "missing_get":
            return
        phone.press(box, gesture)
        if change == "pause_resume":
            phone.tasks.control(phone.task_id, "pause")
            phone.tasks.control(phone.task_id, "resume")
        if change == "stop":
            phone.tasks.control(phone.task_id, "stop")
        if (change == "lost_first" and len(contacts) == 1) or (
            change == "lost_second" and len(contacts) == 2
        ):
            raise TimeoutError("reply lost after contact")

    if change == "lost_park":
        phone.rig.park.side_effect = TimeoutError("park reply lost")
    report = run(phone, press)
    assert report["moved"] and report["status"] in {
        "uncertain",
        "interrupted",
        "clipboard_unconfirmed",
    }
    assert len(contacts) == (2 if change in {"lost_second", "lost_park"} else 1)
    assert phone.bridge.fetch_text() is None
    phone.rig.park.assert_called_once()


def result(status, moved=None, **kw):
    data = {"status": status, **kw}
    if moved is not None:
        data["moved"] = moved
    return NS(is_error=False, structured_content=data, content=[])


@pytest.mark.asyncio
async def test_partial_get_is_reused_after_parking_and_home_is_verified():
    seen = object()
    call = AsyncMock(
        side_effect=[
            result("clipboard_ready", True, ticket="T"),
            result("opened", True),
            seen,
        ]
    )
    screen = ProfileScreen(True, None, call, {"entity_open_profile_shortcuts"})
    assert await screen.launch_profile("tbnalfaro") == (seen, "")
    assert [c.args for c in call.await_args_list] == [
        ("entity_open_profile_shortcuts", {"username": "tbnalfaro"}),
        ("entity_open_profile_shortcuts", {"username": "tbnalfaro", "ticket": "T"}),
        ("peek", {}),
    ]


@pytest.mark.asyncio
async def test_unconfirmed_contact_and_expired_receipt_end_without_any_new_touch():
    for replies in (
        [result("uncertain", True)],
        [result("clipboard_ready", True, ticket="T"), result("expired")],
    ):
        call = AsyncMock(side_effect=replies)
        screen = ProfileScreen(True, None, call, {"entity_open_profile_shortcuts"})
        screen.open_icon = AsyncMock()
        screen.orient = AsyncMock()
        assert (await screen.launch_profile("tbnalfaro"))[0] is None
        screen.open_icon.assert_not_awaited()
        screen.orient.assert_not_awaited()


@pytest.mark.asyncio
async def test_only_a_no_contact_receipt_can_orient_before_grouped_retry():
    seen = object()
    call = AsyncMock(
        side_effect=[result("wrong_page", False), result("opened", True), seen]
    )
    screen = ProfileScreen(True, None, call, {"entity_open_profile_shortcuts"})
    screen.orient = AsyncMock(return_value=(None, {"screen": "shortcuts_home"}))
    assert await screen.launch_profile("tbnalfaro") == (seen, "")
    screen.orient.assert_awaited_once()
    assert [c.args[0] for c in call.await_args_list] == [
        "entity_open_profile_shortcuts",
        "entity_open_profile_shortcuts",
        "peek",
    ]


@pytest.mark.parametrize(
    "mode",
    [
        "success",
        "pause_resume",
        "wrong_username",
        "expired",
        "unknown_ticket",
        "lost_contact",
    ],
)
def test_parked_recovery_rechecks_current_receipt_and_never_repeats(phone, mode):
    def hidden(box, gesture):
        phone.press(box, gesture)
        phone.memory.matches.return_value = False

    ticket = run(phone, hidden)["ticket"]
    phone.memory.matches.return_value = True
    if mode == "pause_resume":
        phone.tasks.control(phone.task_id, "pause")
        phone.tasks.control(phone.task_id, "resume")
    elif mode == "expired":
        phone.bridge._shortcut_text.expires = 0
    elif mode == "unknown_ticket":
        ticket += "!"

    def press(box, gesture):
        phone.press(box, gesture)
        if mode == "lost_contact":
            raise TimeoutError("reply lost")

    report = run(
        phone,
        press,
        username="otro" if mode == "wrong_username" else "tbnalfaro",
        ticket=ticket,
    )
    if mode in {"success", "lost_contact"}:
        assert report == {
            "status": "opened" if mode == "success" else "uncertain",
            "moved": True,
        }
        assert phone.pressed == ["Clipboard", "ProfileGram"]
        assert run(phone, ticket=ticket) == {"status": "expired", "moved": False}
        assert phone.rig.park.call_count == 2
    else:
        assert report == {"status": "expired", "moved": False}
        assert phone.pressed == ["Clipboard"]
        phone.rig.park.assert_called_once()


def test_dispatcher_uses_paired_tool_then_verifies_paste_and_requested_profile(
    observation_blocks,
):
    from test_instagram_navigation import InstagramPhone, names
    from test_instagram_navigation import run as run_request

    class PairedPhone(InstagramPhone):
        async def list_tools(self):
            return [
                *(await super().list_tools()),
                NS(
                    name="entity_open_profile_shortcuts",
                    description="",
                    input_schema={},
                ),
            ]

        async def call_tool(self, name, args):
            if name == "entity_open_profile_shortcuts":
                self.commands.append((name, args))
                assert self.index == 0 and args == {"username": self.username}
                self.index = 2
                return result("opened", True)
            return await super().call_tool(name, args)

    phone = PairedPhone(observation_blocks)
    outcome, summary = run_request(phone)
    assert outcome == "done" and "@chatgptricks" in summary
    assert names(phone) == [
        "entity_open_profile_shortcuts",
        "peek",
        "long_press",
        "tap",
        "tap",
    ]
    assert phone.touches == ["Text", "Paste", "OK"]


@pytest.mark.parametrize(
    "issue",
    [
        "none",
        "hidden_caption",
        "search_profile_swapped",
        "duplicate",
        "weak",
        "wrong_layout",
        "frame_changed",
        "camera_frozen",
        "pause_during_ocr",
        "slow_ocr",
    ],
)
def test_task_134_parked_home_recovers_only_profile_from_ocr_and_fresh_geometry(
    phone, issue
):
    import cv2
    import numpy as np

    from entity.entity.home_shortcuts import CENTERS

    # All ten captions were legible in 987/988 after park. The OCR reader
    # merged whitespace and read one icon glyph as Q. The first camera view
    # under the raised carriage was missing the top-left tile and caption.
    h, w = 844, 390
    glass = np.full((h, w, 3), 170, np.uint8)
    for x, y in CENTERS.values():
        cv2.rectangle(
            glass,
            (round((x - 0.080) * w), round((y - 0.038) * h)),
            (round((x + 0.080) * w), round((y + 0.038) * h)),
            (20, 20, 20),
            -1,
        )
        cv2.circle(glass, (round(x * w), round(y * h)), 10, (60, 60, 60), -1)
    captions = [
        ("Clipboard", 0.146, 0.161),
        ("SSUpload", 0.382, 0.164),
        ("EntityMedia", 0.617, 0.167),
        ("Clean", 0.852, 0.169),
        ("ProfileGram", 0.380, 0.520),
        ("SearchGram", 0.150, 0.520),
        ("Alfonsito", 0.845, 0.520),
        ("Searchx", 0.149, 0.637),
        ("Q", 0.151, 0.699),
        ("Safari", 0.843, 0.748),
        ("SearchTube", 0.149, 0.752),
    ]
    rows = [
        NS(
            text=text,
            confidence=0.98,
            bbox=[(x - 0.02) * w, (y - 0.01) * h, (x + 0.02) * w, (y + 0.01) * h],
        )
        for text, x, y in captions
    ]
    if issue == "hidden_caption":
        rows.pop(4)
    elif issue == "search_profile_swapped":
        rows[4].text, rows[5].text = rows[5].text, rows[4].text
    elif issue == "duplicate":
        rows.append(rows[4])
    elif issue == "weak":
        rows[4].confidence = 0.43
    phone.memory.points = CENTERS
    phone.memory.mapping = np.eye(2, 3)
    phone.memory.matches_structure.return_value = issue != "wrong_layout"

    def clipboard(box, gesture):
        phone.press(box, gesture)
        phone.memory.matches.return_value = False

    token = run(phone, clipboard)["ticket"]
    assert phone.pressed == ["Clipboard"]
    count = 0

    def capture():
        nonlocal count
        count += 1
        frame = glass
        if issue == "frame_changed" and count == 2:
            frame = glass.copy()
            frame[h // 3 : h // 2, : w // 2] = 0
        return NS(
            published_at=frozen if issue == "camera_frozen" else phone.clock.value,
            frame=frame,
        )

    frozen = phone.clock.value
    phone.capture.side_effect = capture

    def read(frame):
        if issue == "pause_during_ocr":
            phone.tasks.control(phone.task_id, "pause")
            phone.tasks.control(phone.task_id, "resume")
        elif issue == "slow_ocr":
            phone.clock.value += 22
        return rows

    args = (phone.rig, phone.capture, phone.press, phone.tasks, "tbnalfaro", token)
    report = pair.open_profile_shortcuts(*args, ocr_reader=lambda: NS(read=read))
    if issue == "none":
        assert report == {"status": "opened", "moved": True}
        assert phone.pressed == ["Clipboard", "ProfileGram"]
        assert pair.open_profile_shortcuts(*args, ocr_reader=lambda: NS(read=read)) == {
            "status": "expired",
            "moved": False,
        }
    else:
        assert (
            report["status"] in {"wrong_page", "expired"} and report["moved"] is False
        )
        assert phone.pressed == ["Clipboard"]


@pytest.mark.parametrize(
    "issue", ["none", "missing", "altered", "merged", "displaced", "weak", "duplicate"]
)
def test_raspberry_134_rereads_only_the_three_missing_captions_in_separate_cells(issue):
    import cv2
    import numpy as np

    from entity.entity.home_shortcuts import CENTERS, HOME_ROWS

    h, w = 900, 428
    glass = np.full((h, w, 3), 170, np.uint8)
    all_rows = []
    # Use one sample pixel to identify which region the OCR double received.
    cell_codes = {}
    for name, (x, y) in CENTERS.items():
        cv2.rectangle(
            glass,
            (round((x - 0.08) * w), round((y - 0.038) * h)),
            (round((x + 0.08) * w), round((y + 0.038) * h)),
            (20, 20, 20),
            -1,
        )
        cv2.circle(glass, (round(x * w), round(y * h)), 10, (60, 60, 60), -1)
        if name in HOME_ROWS[-1]:
            continue
        code = len(cell_codes) + 1
        cell_codes[code] = name
        cx, cy = round(x * w), round((y + 0.052) * h)
        glass[cy - 2 : cy + 3, cx - 2 : cx + 3] = code
        if name in {"SearchGram", "ProfileGram"}:
            continue
        # These are the actual merged/corrupted reads from the Pi's full frame.
        text = "dEntity Media" if name == "Entity Media" else name
        all_rows.append(
            NS(text=text, confidence=0.98, bbox=(cx - 20, cy - 7, cx + 20, cy + 7))
        )
    all_rows.append(
        NS(text="SearchGram ProfileGram", confidence=0.98, bbox=(18, 460, 204, 475))
    )
    recovered = []

    def read(frame):
        if frame.shape[:2] == (h, w):
            return all_rows
        ch, cw = frame.shape[:2]
        assert abs(cw - 2 * 0.113 * w) < 2 and abs(ch - 2 * 0.021 * h) < 2
        label = cell_codes[frame[ch // 2, cw // 2, 0]]
        recovered.append(label)
        word = NS(
            text=label,
            confidence=0.99,
            bbox=(cw * 0.15, ch * 0.25, cw * 0.85, ch * 0.75),
        )
        if label == "ProfileGram":
            if issue == "missing":
                return []
            if issue == "altered":
                word.text = "dProfileGram"
            if issue == "merged":
                word.text = "SearchGram ProfileGram"
            if issue == "displaced":
                word.bbox = (0, 0, 2, 2)
            if issue == "weak":
                word.confidence = 0.65
            if issue == "duplicate":
                return [word, word]
        return [word]

    assert pair._home_captions(glass, CENTERS, NS(read=read)) is (issue == "none")
    assert recovered == ["Entity Media", "SearchGram", "ProfileGram"]


@pytest.mark.parametrize(
    "interrupt_at", [None, "after_get", "after_field", "missing_get", "lost_done"]
)
def test_saved_prompt_uses_initial_home_only_and_one_final_park(
    phone, monkeypatch, interrupt_at
):
    points = {
        "field": (0.147, 0.203),
        "paste": (0.1305, 0.2635),
        "done": (0.733, 0.294),
    }
    saved = NS(points=points, revision="learned")
    monkeypatch.setattr(pair, "load_profile_input", lambda: saved)
    actions = []
    locations = []

    def press(box, gesture):
        actions.append(gesture)
        locations.append(pair.center_of(box))
        # No capture, previous park, or model read can occur between two contacts.
        phone.rig.park.assert_not_called()
        assert phone.capture.call_count == 1
        if len(actions) == 1 and interrupt_at != "missing_get":
            assert phone.bridge.fetch_text() == "tbnalfaro"
        if (
            len(actions) == 1
            and interrupt_at == "after_get"
            or len(actions) == 3
            and interrupt_at == "after_field"
        ):
            phone.tasks.control(phone.task_id, "pause")
            phone.tasks.control(phone.task_id, "resume")
        if len(actions) == 5 and interrupt_at == "lost_done":
            raise OSError("lost reply")

    result = pair.open_profile_shortcuts(
        phone.rig, phone.capture, press, phone.tasks, "tbnalfaro", replay_prompt=True
    )
    phone.rig.park.assert_called_once()
    assert phone.capture.call_count == 1
    if interrupt_at is None:
        assert result == {"status": "submitted", "moved": True, "revision": "learned"}
        assert actions == [
            "home_shortcut_tap",
            "home_shortcut_tap",
            "long_press",
            "tap",
            "tap",
        ]
        assert locations == [
            pair.center_of(phone.memory.icon_box(label))
            for label in ("Clipboard", "ProfileGram")
        ] + list(points.values())
    else:
        assert result["moved"] and result["status"] in {
            "interrupted",
            "clipboard_unconfirmed",
            "uncertain",
        }
        assert (
            len(actions)
            == {"after_get": 1, "after_field": 3, "missing_get": 1, "lost_done": 5}[
                interrupt_at
            ]
        )
    with pytest.raises(ToolError, match="already started"):
        pair.open_profile_shortcuts(
            phone.rig,
            phone.capture,
            press,
            phone.tasks,
            "tbnalfaro",
            replay_prompt=True,
        )


def test_no_saved_prompt_leaves_visual_route_available(phone, monkeypatch):
    monkeypatch.setattr(pair, "load_profile_input", lambda: None)
    assert pair.open_profile_shortcuts(
        phone.rig,
        phone.capture,
        phone.press,
        phone.tasks,
        "tbnalfaro",
        replay_prompt=True,
    ) == {"moved": False, "status": "unavailable"}
    assert phone.pressed == [] and phone.capture.call_count == 0
    assert run(phone)["status"] == "opened"


@pytest.mark.asyncio
async def test_saved_sequence_verifies_its_final_attached_camera_only():
    import json

    final = NS(
        is_error=False,
        structured_content=None,
        content=[
            NS(
                type="text",
                text=json.dumps(
                    {"status": "submitted", "moved": True, "revision": "learned"}
                ),
            ),
            NS(type="image"),
        ],
    )
    call = AsyncMock(return_value=final)
    screen = ProfileScreen(True, None, call, {"entity_replay_profilegram"})
    screen.confirm_profile_destination = AsyncMock(return_value=(final, "verified"))
    assert await screen.profile("tbnalfaro") == (final, "verified")
    assert screen.result is final
    call.assert_awaited_once_with(
        "entity_replay_profilegram", {"username": "tbnalfaro"}
    )


@pytest.mark.asyncio
async def test_uncertain_saved_sequence_never_restarts_visually():
    call = AsyncMock(return_value=result("uncertain", True))
    screen = ProfileScreen(True, None, call, {"entity_replay_profilegram"})
    screen.launch_profile = AsyncMock()
    assert (await screen.profile("tbnalfaro"))[0] is None
    screen.launch_profile.assert_not_called()
