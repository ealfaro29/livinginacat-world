import base64
import json
import time
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import cv2
import numpy as np
import pytest

from entity.common.listing import Element, format_elements, parse_row
from entity.contract.dto import ToolCall
from entity.contract.observation import OBSERVATION_META, view_metadata
from entity.entity import dispatcher
from entity.entity.instagram_follow import (
    _primary_label,
    _relationship,
    follow_remainder,
)
from entity.entity.safari_navigation import observation

USER = "tbnalfaro"
COMMAND = f"Busca @{USER} en Instagram y siguelo"
BOX = (0.14, 0.415, 0.29, 0.45)


def profile(
    blocks,
    label,
    *,
    username=USER,
    source="camera",
    age=0,
    overlay=False,
    only_suggestions=False,
    heading="Suggested for you",
    no_counters=False,
    control_box=BOX,
):
    rows = [Element(0, "text", username, (0.35, 0.06, 0.66, 0.09), 0.99)]
    if not no_counters:
        for index, (text, x) in enumerate(
            [("Posts", 0.33), ("Followers", 0.56), ("Following", 0.80)], 1
        ):
            rows.append(
                Element(index, "text", text, (x - 0.06, 0.23, x + 0.06, 0.25), 0.98)
            )
    if not only_suggestions:
        rows.append(Element(4, "text", label, control_box, 0.98))
    rows.extend(
        [
            Element(5, "text", heading, (0.12, 0.55, 0.60, 0.59), 0.99),
            Element(6, "text", "Follow", (0.25, 0.63, 0.50, 0.67), 0.98),
        ]
    )
    if overlay:
        rows.append(Element(7, "text", "instagram.com", (0.25, 0.86, 0.53, 0.89), 0.99))
    image, listing = blocks(source=source, listing=format_elements(rows))
    image["_meta"][OBSERVATION_META]["observed_after"] = time.time() - age
    return NS(
        is_error=False,
        content=[
            NS(
                type="image",
                data=image["data"],
                mime_type=image["mime_type"],
                meta=image["_meta"],
            ),
            NS(**listing),
        ],
    )


def reader(*, author=USER, bad_label=None, bad_id=None):
    async def chat(history, tools):
        assert [t["name"] for t in tools] == ["read_profile_relationship"]
        row = parse_row(history[-1].content[1].text)
        call = ToolCall(
            "read",
            "read_profile_relationship",
            {
                "username": author,
                "label": bad_label if bad_label is not None else row.label,
                "row": bad_id if bad_id is not None else row.id,
            },
        )
        return NS(refused=False, tool_calls=[call])

    return NS(chat=AsyncMock(side_effect=chat), aclose=AsyncMock())


async def dispatch(monkeypatch, first, mcp_call, provider, command=COMMAND):
    route = AsyncMock(return_value=(first, "ProfileGram"))
    monkeypatch.setattr(dispatcher, "open_instagram_profile", route)
    mcp = NS(list_tools=AsyncMock(return_value=[]), call_tool=mcp_call)
    result = await dispatcher.run_request(command, mcp, lambda: provider)
    assert route.await_args.args[0].username == USER
    provider.aclose.assert_awaited_once()
    return result


@pytest.mark.parametrize(
    ("instruction", "rest"),
    [
        ("siguelo", ""),
        ("Síguelo y luego dale like al post", "dale like al post"),
        ("Follow them, and return Home", "return Home"),
        ("follow the page", ""),
        ("follow this page", ""),
        ("le dé seguir", ""),
        ("sigue esta página", ""),
        ("do not follow the page", None),
        ("follow the page on Facebook", None),
        ("no le dé seguir", None),
        ("SeguÍ a @tbnalfaro en Instagram", ""),
        ("follow @tbnalfaro on instagram", ""),
        ("follow tbnalfaro on instagram", ""),
        ("Sigue a tbnalfaro en Instagram", ""),
        ("follow tbnalfaro in instagram", ""),
        ("follow tbnalfaro", None),
        ("don't follow them", None),
        ("¿Seguilo?", None),
        ("follow @someone on Instagram", None),
        ("si tiene un gato, siguelo", None),
        ("follow them only if it is public", None),
        ("Unfollow them", None),
        ("dejá de seguirlo", None),
    ],
)
def test_explicit_follow_for_this_account(instruction, rest):
    assert follow_remainder(instruction, USER) == rest


@pytest.mark.parametrize(
    ("before", "after", "text"),
    [
        ("Seguir", "Siguiendo", "seguís"),
        ("Follow", "Requested", "pendiente"),
        ("Following", None, "seguís"),
        ("Solicitado", None, "pendiente"),
    ],
)
async def test_follows_once_or_preserves_existing_relationship(
    monkeypatch, observation_blocks, before, after, text
):
    async def tapped(name, args):
        assert name == "tap" and args == {"bbox": list(BOX)}
        return profile(observation_blocks, after)

    phone = AsyncMock(side_effect=tapped)
    outcome, summary = await dispatch(
        monkeypatch, profile(observation_blocks, before), phone, reader()
    )
    assert outcome == "done" and USER in summary and text in summary
    assert phone.await_count == (1 if after else 0)


async def test_website_follow_without_at_sign_uses_the_dedicated_route(monkeypatch):
    view = object()
    shortcut = AsyncMock(return_value=(view, "ProfileGram"))
    follow = AsyncMock(return_value=(view, "Following was confirmed"))
    generic = AsyncMock(side_effect=AssertionError("Manual navigation"))
    monkeypatch.setattr(dispatcher, "open_instagram_profile", shortcut)
    monkeypatch.setattr(dispatcher, "follow_profile", follow)
    monkeypatch.setattr(dispatcher, "_run_available", generic)
    monkeypatch.setattr(dispatcher, "_remember_terminal_profile", AsyncMock())
    mcp = NS(list_tools=AsyncMock(return_value=[]), call_tool=AsyncMock())

    outcome, _ = await dispatcher.run_request(
        "Follow evolving.ai on instagram", mcp, reader
    )

    assert outcome == "done"
    request = shortcut.await_args.args[0]
    assert request.username == "evolving.ai"
    assert follow.await_args.args[:2] == (view, request)
    generic.assert_not_called()


@pytest.fixture
def follow_directory(tmp_path, monkeypatch):
    from board_phone import shortcut_grid_image

    from entity.entity import action_memory, shortcut_memory

    directory = tmp_path / "iphone" / "calibration"
    directory.mkdir(parents=True)
    (directory / "bundle.json").write_text(
        json.dumps(
            {
                "cam_size": [500, 1082],
                "pct_to_cam": [[1, 0, 0], [0, 1, 0]],
                "screen_dimension": {"width": 390, "height": 844},
            }
        ),
        encoding="utf-8",
    )
    image, _ = shortcut_grid_image()
    shortcut_memory.enroll_native_shortcut_memory(directory, image)
    monkeypatch.setattr(action_memory.paths, "calibration_dir", lambda: directory)
    return directory


async def test_follow_memory_enrolls_replays_and_tracks_a_changed_bio(
    monkeypatch, observation_blocks, follow_directory
):
    from entity.common.bbox import center_of
    from entity.entity.action_memory import INSTAGRAM_FOLLOW, load_action

    async def run(box, outcome):
        async def tapped(name, args):
            assert name == "tap"
            return profile(observation_blocks, outcome, control_box=box)

        phone = AsyncMock(side_effect=tapped)
        before = profile(observation_blocks, "Follow", control_box=box)
        assert (await dispatch(monkeypatch, before, phone, reader()))[0] == "done"
        return phone.await_args.args[1]["bbox"]

    first = await run(BOX, "Following")
    saved = load_action(INSTAGRAM_FOLLOW)
    assert saved.points["follow"] == center_of(first)
    assert (
        json.dumps(USER).encode()
        not in (follow_directory / "action-memory.sqlite3").read_bytes()
    )
    shifted_text = (BOX[0] + 0.012, BOX[1], BOX[2] + 0.012, BOX[3])
    second = await run(shifted_text, "Requested")
    assert center_of(second) == pytest.approx(saved.points["follow"])
    assert load_action(INSTAGRAM_FOLLOW) == saved
    lower_row = (0.19, 0.495, 0.32, 0.523)
    third = await run(lower_row, "Following")
    assert center_of(third) == center_of(lower_row)
    assert load_action(INSTAGRAM_FOLLOW).points["follow"] == center_of(lower_row)
    never_tap = AsyncMock(
        side_effect=AssertionError("relationship already established")
    )
    await dispatch(
        monkeypatch, profile(observation_blocks, "Following"), never_tap, reader()
    )
    never_tap.assert_not_awaited()


@pytest.mark.parametrize(
    "case", ["already_following", "pending", "unchanged", "lost_ack", "wrong_account"]
)
async def test_follow_memory_needs_acknowledged_contact_and_new_owner_state(
    case, follow_directory, observation_blocks, monkeypatch
):
    from entity.entity.action_memory import INSTAGRAM_FOLLOW, load_action

    async def operate(name, args):
        if name == "tap" and case == "lost_ack":
            raise OSError("connection closed after sending tap")
        return profile(
            observation_blocks,
            "Follow" if case == "unchanged" else "Following",
            username="elsewhere" if case == "wrong_account" else USER,
        )

    initial = {"already_following": "Following", "pending": "Requested"}.get(
        case, "Follow"
    )
    phone = AsyncMock(side_effect=operate)
    await dispatch(monkeypatch, profile(observation_blocks, initial), phone, reader())
    assert load_action(INSTAGRAM_FOLLOW) is None
    assert sum(item.args[0] == "tap" for item in phone.await_args_list) == (
        initial == "Follow"
    )


@pytest.mark.parametrize(
    "scenario",
    [
        "wrong_title",
        "wrong_visual_author",
        "wrong_row",
        "wrong_label",
        "old",
        "screenshot",
        "browser",
        "no_counters",
        "only_suggestions",
        "unfollow",
        "counter_as_action",
    ],
)
async def test_unverified_identity_or_control_never_taps(
    monkeypatch, observation_blocks, scenario
):
    first = profile(
        observation_blocks,
        "Unfollow" if scenario == "unfollow" else "Follow",
        username="tbnalfar0" if scenario == "wrong_title" else USER,
        age=90 if scenario == "old" else 0,
        overlay=scenario == "browser",
        only_suggestions=scenario == "only_suggestions",
        no_counters=scenario == "no_counters",
        source="screenshot" if scenario == "screenshot" else "camera",
    )
    provider = reader(
        author="other" if scenario == "wrong_visual_author" else USER,
        bad_id={"wrong_row": 6, "counter_as_action": 3}.get(scenario),
        bad_label="Following" if scenario == "wrong_label" else None,
    )
    phone = AsyncMock(return_value=first)
    assert (await dispatch(monkeypatch, first, phone, provider))[0] == "failed"
    assert all(c.args[0] == "peek" for c in phone.await_args_list)


@pytest.mark.parametrize(
    "after", ["Follow", "wrong_author", "old_confirmation", "lost_but_followed"]
)
async def test_checks_post_contact_evidence_without_repeating_touch(
    monkeypatch, observation_blocks, after
):
    async def operate(name, args):
        if after == "lost_but_followed" and name == "tap":
            raise OSError("reply lost")
        return profile(
            observation_blocks,
            "Follow" if after == "Follow" else "Following",
            username="wrong" if after == "wrong_author" else USER,
            age=8 if after == "old_confirmation" else 0,
        )

    phone = AsyncMock(side_effect=operate)
    outcome, _ = await dispatch(
        monkeypatch, profile(observation_blocks, "Follow"), phone, reader()
    )
    assert outcome == ("done" if after == "lost_but_followed" else "failed")
    assert [call.args[0] for call in phone.await_args_list].count("tap") == 1


async def test_after_confirmation_only_other_explicit_steps_reach_agent(
    monkeypatch, observation_blocks
):
    first = profile(observation_blocks, "Following")
    handoff = AsyncMock(return_value=("done", "Likes verified"))
    monkeypatch.setattr(dispatcher, "_run_available", handoff)
    await dispatch(
        monkeypatch,
        first,
        AsyncMock(),
        reader(),
        COMMAND + " y dale like al post más nuevo",
    )
    assert handoff.await_args.args[0] == "dale like al post más nuevo"
    assert handoff.await_args.kwargs["verified_start"][1] is first


@pytest.mark.parametrize(
    "heading",
    ["Suggested foryou", "Suggestedforyou", "Sugerencias parati", "Cuentas sugeridas"],
)
def test_missing_owner_button_never_uses_a_suggested_account(
    observation_blocks, heading
):
    snap = observation(
        profile(observation_blocks, "Follow", only_suggestions=True, heading=heading)
    )
    assert _primary_label(snap) is None


def paired_row(label, *, blue, small=False, colors=None, message_visible=True):
    image = np.full((844, 390, 3), 20, dtype=np.uint8)
    cv2.rectangle(
        image, (10, 235), (193, 270), (162, 76, 25) if blue else (26, 26, 26), -1
    )
    cv2.rectangle(image, (198, 235), (378, 270), (26, 26, 26), -1)
    if colors:
        left, right, peer = colors
        cv2.rectangle(image, (10, 235), (102, 270), left, -1)
        cv2.rectangle(image, (103, 235), (193, 270), right, -1)
        cv2.rectangle(image, (198, 235), (378, 270), peer, -1)
    if message_visible:
        cv2.putText(
            image,
            "Message",
            (250, 261),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.6,
            (240, 240, 240),
            2,
            cv2.LINE_AA,
        )
    bounds = (0.15, 0.286, 0.37, 0.313)
    (tw, _), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 1)
    cv2.putText(
        image,
        label,
        (101 - tw // 2, 261),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.6,
        (240, 240, 240),
        2,
        cv2.LINE_AA,
    )
    values = [
        (USER, (0.15, 0.05, 0.41, 0.091)),
        ("posts", (0.30, 0.18, 0.41, 0.20)),
        ("followers", (0.50, 0.18, 0.65, 0.20)),
        ("following", (0.74, 0.18, 0.90, 0.20)),
        ("784", (0.51, 0.15, 0.64, 0.175)),
        ("432", (0.76, 0.15, 0.88, 0.175)),
        ("No posts yet", (0.32, 0.90, 0.70, 0.93)),
        (label, bounds),
        ("Message", (0.65, 0.29, 0.82, 0.315)),
        ("Suggested foryou", (0.03, 0.345, 0.36, 0.37)),
        ("Follow", (0.56, 0.57, 0.68, 0.60)),
    ]
    listing = format_elements(
        Element(i, "text", txt, box, 0.99) for i, (txt, box) in enumerate(values)
    )
    if small:
        image = cv2.resize(image, (3, 7))
    binary = cv2.imencode(".jpg", image)[1].tobytes()
    metadata = view_metadata(
        binary, listing, source="camera", observed_after=time.time()
    )
    return observation(
        NS(
            is_error=False,
            content=[
                NS(
                    type="image",
                    data=base64.b64encode(binary).decode(),
                    mime_type="image/jpeg",
                    meta={OBSERVATION_META: metadata},
                ),
                NS(type="text", text=listing),
            ],
        )
    )


@pytest.mark.parametrize(
    ("label", "state", "blue"),
    [
        ("Follow", "follow", True),
        ("Following", "following", False),
        ("Solicitado", "requested", False),
    ],
)
async def test_reads_labeled_action_row_locally(label, state, blue):
    view = paired_row(label, blue=blue)
    provider = reader()
    assert await _relationship(view, USER, provider) == (
        state,
        (0.15, 0.286, 0.37, 0.313),
    )
    provider.chat.assert_not_awaited()


@pytest.mark.parametrize(
    ("label", "state", "accent", "visible", "accepted"),
    [
        ("Following", "following", False, True, True),
        ("Solicitado", "requested", False, True, True),
        ("Follow", "follow", False, True, False),
        ("Follow", "follow", True, True, True),
        ("Following", "following", True, True, False),
        ("Following", "following", False, False, False),
        ("Following?", "following", False, True, False),
    ],
)
def test_action_row_under_the_blue_cast_observed_on_task_161(
    label, state, accent, visible, accepted
):
    from entity.entity.instagram_follow import _paired_control

    wings = ((192, 85, 30), (189, 80, 25)) if accent else ((72, 44, 27), (61, 38, 23))
    view = paired_row(
        label, blue=False, colors=(*wings, (62, 38, 23)), message_visible=visible
    )
    assert _paired_control(view, _primary_label(view), state) is accepted


@pytest.mark.parametrize("confirm", [True, False])
async def test_missing_counter_uses_exact_decision_and_same_frame_button(
    monkeypatch, confirm
):
    from dataclasses import replace

    from entity.entity import instagram_identity

    # The 155 destination has three counter captions; the tiny number above the
    # final caption was lost to OCR. The action row is still perfectly legible.
    observed = paired_row("Follow", blue=True)
    view = replace(
        observed,
        elements=tuple(e for e in observed.elements if e.label != "432"),
        quality_warning=_DARK_NOTICE,
    )
    identity = AsyncMock(return_value=confirm)
    monkeypatch.setattr(instagram_identity, "decided_profile", identity)
    provider = reader()
    value = await _relationship(view, USER, provider)
    assert value == (("follow", (0.15, 0.286, 0.37, 0.313)) if confirm else None)
    identity.assert_awaited_once_with(view, USER)
    provider.chat.assert_not_awaited()


async def test_disagreeing_colors_require_an_independent_reading():
    view = paired_row("Following", blue=True)
    provider = reader(author="another.account")
    assert await _relationship(view, USER, provider) is None
    provider.chat.assert_awaited_once()


async def test_tiny_camera_frame_defers_to_independent_reader():
    view = paired_row("Follow", blue=True, small=True)
    provider = reader(author="another.account")
    assert await _relationship(view, USER, provider) is None
    provider.chat.assert_awaited_once()


def sparse_profile_result(warning, *, source="camera", age=0, defect=None):
    from entity.core.vision.util import decode_image

    view = paired_row("Following", blue=False)
    image = decode_image(view.frame.data)
    h, w = image.shape[:2]
    rows = [r for r in view.ocr if r.label not in {"Suggested foryou", "Follow"}]
    for row in rows:
        if row.label not in {USER, "No posts yet"}:
            continue
        a, b, c, d = row.bbox
        x, y, xx, yy = round(a * w), round(b * h), round(c * w), round(d * h)
        (cw, ch), _ = cv2.getTextSize(row.label, cv2.FONT_HERSHEY_SIMPLEX, 1.0, 2)
        scale = 0.96 * min((xx - x) / cw, (yy - y) / ch)
        cv2.putText(
            image,
            row.label,
            (x, yy - 1),
            cv2.FONT_HERSHEY_SIMPLEX,
            scale,
            (202, 202, 202),
            2,
            cv2.LINE_AA,
        )
        if row.label == "No posts yet" and defect != "covered_badge":
            radius = round(w * 0.1)
            cv2.circle(
                image,
                (w // 2, y - radius - round(w * 0.05)),
                radius,
                (200, 200, 200),
                2,
                cv2.LINE_AA,
            )
        if row.label == USER and defect == "covered_title":
            image[y : yy + 1, x : xx + 1] = 18
    if defect == "unsharp":
        image = cv2.GaussianBlur(image, (31, 31), 6)
    if defect == "sheet":
        rows.append(Element(14, "text", "Report", (0.29, 0.65, 0.66, 0.69), 0.99))
    listing = format_elements(rows)
    binary = cv2.imencode(".jpg", image)[1].tobytes()
    meta = view_metadata(
        binary,
        listing,
        source=source,
        observed_after=time.time() - age,
        quality_warning=warning,
    )
    return NS(
        is_error=False,
        content=[
            NS(
                type="image",
                data=base64.b64encode(binary).decode(),
                mime_type="image/jpeg",
                meta={OBSERVATION_META: meta},
            ),
            NS(type="text", text=listing),
        ],
    )


_DARK_NOTICE = "⚠ camera: image dark — the screen is dim/asleep or exposure is stale (median 23) — labels in this view may be wrong or missing."


@pytest.mark.parametrize("streak", [False, True])
async def test_local_sparse_dark_profile_on_destination_and_follow_does_not_toggle(
    streak, monkeypatch
):
    from entity.common import config
    from entity.core.vision.quality import PERSIST_REMINDER
    from entity.entity.instagram_follow import (
        follow_profile,
        verified_profile_observation,
    )
    from entity.entity.instagram_navigation import ProfileScreen

    monkeypatch.setattr(config.CONFIG.decision, "verify_instagram_profile", False)
    warning = _DARK_NOTICE + (" " + PERSIST_REMINDER.format(n=3) if streak else "")
    raw = sparse_profile_result(warning)
    assert observation(raw) is None
    assert verified_profile_observation(raw, USER).quality_warning == warning
    call = AsyncMock(
        side_effect=AssertionError("A verified Following button needs no action")
    )
    provider = reader()
    screen = ProfileScreen(True, lambda: provider, call, {"tap", "peek"})
    screen.result = raw
    verified, read = await screen.see("Read the profile", destination_username=USER)
    assert verified and read == {"screen": "destination", "username": USER}
    final, summary = await follow_profile(
        raw, NS(username=USER, language="es"), call, lambda: provider
    )
    assert final is raw and USER in summary
    provider.chat.assert_not_called()
    call.assert_not_called()


@pytest.mark.parametrize(
    ("warning", "source", "age", "defect", "username"),
    [
        (_DARK_NOTICE, "camera", 60, None, USER),
        (_DARK_NOTICE, "screenshot", 0, None, USER),
        (_DARK_NOTICE, "camera", 0, None, "elsewhere"),
        (_DARK_NOTICE, "camera", 0, "sheet", USER),
        (_DARK_NOTICE, "camera", 0, "covered_title", USER),
        (_DARK_NOTICE, "camera", 0, "covered_badge", USER),
        (_DARK_NOTICE, "camera", 0, "unsharp", USER),
        (_DARK_NOTICE + " Other damage.", "camera", 0, None, USER),
        (
            _DARK_NOTICE.replace(
                " — labels", "; 20% of the view washed out to white — labels"
            ),
            "camera",
            0,
            None,
            USER,
        ),
        ("image blurry", "camera", 0, None, USER),
    ],
)
async def test_warned_profile_read_refuses_stale_ambiguous_or_obscured_frame(
    warning, source, age, defect, username
):
    from entity.entity.instagram_follow import (
        follow_profile,
        verified_profile_observation,
    )

    raw = sparse_profile_result(warning, source=source, age=age, defect=defect)
    assert verified_profile_observation(raw, username) is None
    call = AsyncMock(return_value=raw)
    provider = reader()
    result, _ = await follow_profile(
        raw, NS(username=username, language="es"), call, lambda: provider
    )
    assert result is None and all(c.args[0] == "peek" for c in call.await_args_list)
    provider.chat.assert_not_called()
