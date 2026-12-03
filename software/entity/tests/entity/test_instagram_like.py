import base64
import time
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import cv2
import numpy as np
import pytest

from entity.common.listing import Element, format_elements
from entity.contract.dto import ToolCall
from entity.contract.observation import OBSERVATION_META, view_metadata
from entity.entity.instagram_like import PostLike, reaction_row, requests_post_like


def photo(*, filled=False, count="2118", x=47, media=1, bubble=True):
    frame = np.full((900, 428, 3), 20, np.uint8)
    rng = np.random.default_rng(12)
    art = rng.integers(45, 200, size=(16, 12, 3), dtype=np.uint8)
    frame[180:782] = cv2.resize(art if media == 1 else art // 4, (428, 602))
    pts = np.array(
        [
            (0, -6),
            (5, -11),
            (11, -11),
            (15, -8),
            (16, -2),
            (14, 4),
            (0, 16),
            (-14, 4),
            (-16, -2),
            (-15, -8),
            (-11, -11),
            (-5, -11),
        ],
        dtype=np.int32,
    ) + [x, 805]
    color = (40, 30, 236) if filled else (237, 237, 237)
    if filled:
        cv2.fillPoly(frame, [pts], color, cv2.LINE_AA)
    else:
        cv2.polylines(frame, [pts], True, color, 2, cv2.LINE_AA)
    cv2.putText(
        frame, count, (75, 812), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (215, 215, 215), 1
    )
    if bubble:
        cv2.circle(frame, (145, 805), 13, (235, 235, 235), 2, cv2.LINE_AA)
    return cv2.imencode(".jpg", frame)[1].tobytes()


def screen(jpeg, *, modal=None, source="camera", age=0, items=()):
    if modal:
        items = [Element(1, "text", modal, (0.38, 0.4, 0.62, 0.435), 0.99)]
    listing = format_elements(items)
    meta = view_metadata(jpeg, listing, source=source, observed_after=time.time() - age)
    return NS(
        is_error=False,
        content=[
            NS(
                type="image",
                mime_type="image/jpeg",
                data=base64.b64encode(jpeg).decode(),
                meta={OBSERVATION_META: meta},
            ),
            NS(type="text", text=listing),
        ],
    )


def verifier(
    author="Artist",
    detail=True,
    heart="empty",
    media=(0.04, 0.18, 0.96, 0.84),
    clear=True,
):
    decision = ToolCall(
        "read",
        "read_instagram_post",
        {
            "author": author,
            "detail": detail,
            "heart": heart,
            "media": list(media),
            "clear_center": clear,
        },
    )
    return NS(chat=AsyncMock(return_value=NS(tool_calls=[decision], refused=False)))


@pytest.mark.parametrize(
    ("task", "expected"),
    [
        ("dale like al post mas nuevo", True),
        ("dale me gusta a la publicación de hoy", True),
        ("like the newest post", True),
        ("like al ultimo post de @ivanelgrande", True),
        ("like a la última publicación de @gato", True),
        ("like latest post by @gato", True),
        ("no le des like al último post", False),
        ("give the photo a like", True),
        ("open the post and count the likes", False),
        ("don't like the post", False),
        ("no le des like al post", False),
        ("like the latest comment", False),
    ],
)
def test_explicit_like(task, expected):
    assert requests_post_like(task) is expected


@pytest.mark.parametrize(
    ("filled", "count", "expected"),
    [(False, "2118", False), (False, "2123", False), (True, "2118", True)],
)
def test_primary_heart_reads_pixels_not_counts(filled, count, expected):
    row = reaction_row(photo(filled=filled, count=count))
    assert row and row.filled is expected
    assert row.box[0] < 0.11 < row.box[2] and row.box[1] < 0.894 < row.box[3]


def test_comment_heart_and_post_art_without_action_row_are_not_evidence():
    assert reaction_row(photo(filled=True, x=389)) is None
    assert reaction_row(photo(filled=True, bubble=False, count="")) is None


def test_annotated_heart_is_one_control_and_two_distinct_rows_are_ambiguous():
    base = np.full((844, 390, 3), 20, np.uint8)
    original = cv2.imdecode(np.frombuffer(photo(), np.uint8), cv2.IMREAD_COLOR)
    base[155:750, 2:285] = cv2.resize(original, (283, 595))
    # The green detector box and the white outline can each supply a contour
    # of the same icon in the light/dark masks of the annotated tool JPEG.
    cv2.rectangle(base, (17, 674), (50, 704), (0, 255, 0), 2)
    row = reaction_row(cv2.imencode(".jpg", base)[1].tobytes())
    assert row is not None and not row.filled
    base[435:477] = base[671:713]
    assert reaction_row(cv2.imencode(".jpg", base)[1].tobytes()) is None


def test_small_camera_outline_with_flat_outer_notch_and_heart_shaped_opening():
    image = np.full((844, 390, 3), 25, np.uint8)
    # A one-pixel outer notch and rounded tips like those photographed on iOS.
    outside = [
        (0, 2),
        (5, 0),
        (10, 0),
        (12, 1),
        (15, 0),
        (18, 0),
        (23, 3),
        (23, 8),
        (20, 13),
        (12, 20),
        (3, 13),
        (0, 8),
    ]
    inside = [
        (0, 2),
        (4, 0),
        (6, 0),
        (9, 4),
        (12, 0),
        (15, 0),
        (18, 2),
        (18, 6),
        (15, 11),
        (9, 15),
        (3, 10),
        (0, 6),
    ]
    cv2.fillPoly(image, [np.array(outside, np.int32) + [12, 709]], (225,) * 3)
    cv2.fillPoly(image, [np.array(inside, np.int32) + [15, 711]], (25,) * 3)
    cv2.circle(image, (65, 718), 11, (220,) * 3, 2, cv2.LINE_AA)
    jpeg = cv2.imencode(".jpg", image)[1].tobytes()
    row = reaction_row(jpeg)
    assert row is not None and not row.filled
    assert row.box[0] < 24 / 390 < row.box[2] and row.box[1] < 719 / 844 < row.box[3]


def grid_photo(author):
    labels = [
        (author, 0.36, 0.08),
        ("20", 0.4, 0.2),
        ("320", 0.62, 0.2),
        ("17", 0.82, 0.2),
        ("posts", 0.4, 0.24),
        ("followers", 0.62, 0.24),
        ("following", 0.82, 0.24),
        ("Message", 0.5, 0.46),
    ]
    items = [
        Element(i, "text", text, (x - 0.04, y - 0.01, x + 0.04, y + 0.01), 0.99)
        for i, (text, x, y) in enumerate(labels)
    ]
    return screen(photo(bubble=False, count=""), items=items)


@pytest.mark.asyncio
async def test_missing_reaction_row_allows_only_verified_grid_navigation():
    guard = PostLike("artist", "en", "like their post")
    thumb = ToolCall("open", "tap", {"bbox": [0.10, 0.75, 0.18, 0.85]})
    guess = ToolCall("guess", "tap", {"bbox": [0.04, 0.83, 0.08, 0.86]})
    guard.start_from_profile(grid_photo("artist"))
    assert guard.allow(thumb) is None
    missing = screen(photo(bubble=False, count=""))
    await guard.inspect(missing, verifier(), "tap")
    assert guard.allow(guess)
    await guard.inspect(grid_photo("other"), verifier(), "peek")
    assert guard.allow(thumb)


@pytest.mark.asyncio
async def test_dispatcher_turns_heart_request_into_one_double_tap_then_confirms():
    from entity.contract.dto import AssistantMessage, FinishReason
    from entity.entity import dispatcher

    heart = list(reaction_row(photo()).box)
    grid_box = [0.10, 0.75, 0.18, 0.85]
    tools = [
        NS(name=name, description=name, input_schema={"type": "object"})
        for name in ("peek", "tap", "double_tap")
    ]
    choices = iter(
        [
            ToolCall("open", "tap", {"bbox": grid_box}),
            ToolCall("like", "tap", {"bbox": heart}),
            ToolCall("again", "tap", {"bbox": heart}),
            ToolCall("finish", "finish_task", {"outcome": "done", "summary": "Liked."}),
        ]
    )
    readings = iter(["empty", "filled"])

    async def chat(history, offered):
        if offered[0]["name"] == "read_instagram_post":
            decision = await verifier(author="artist", heart=next(readings)).chat()
            choice = decision.tool_calls[0]
        else:
            choice = next(choices)
        return AssistantMessage("", [choice], FinishReason.TOOL_CALLS)

    contacts = []

    async def physical(name, args):
        contacts.append((name, args))
        if len(contacts) == 1:
            assert (name, args) == ("tap", {"bbox": grid_box})
            return screen(photo())
        assert len(contacts) == 2 and name == "double_tap"
        assert args["bbox"] == [0.47, 0.49, 0.53, 0.53]
        return screen(photo(filled=True))

    provider = NS(chat=chat, aclose=AsyncMock())
    outcome = await dispatcher._run_available(
        "like this post",
        NS(call_tool=physical),
        lambda: provider,
        tools,
        verified_start=("Profile visible.", grid_photo("artist")),
        post_like=PostLike("artist", "en", "like this post"),
    )
    assert outcome == ("done", "Liked.") and len(contacts) == 2


@pytest.mark.asyncio
async def test_a_prefetched_filled_frame_cannot_confirm_a_later_double_tap():
    guard = PostLike("artist", "en", "like this post")
    earlier = screen(photo(filled=True))
    await guard.inspect(screen(photo()), verifier(), "peek")
    tap = guard.preferred_gesture(
        ToolCall("heart", "tap", {"bbox": list(guard.row.box)})
    )
    assert tap.name == "double_tap" and guard.allow(tap) is None
    await guard.inspect(earlier, verifier(heart="filled"), "peek")
    assert not guard.confirmed


@pytest.mark.asyncio
async def test_one_tap_and_matched_fill_required():
    guard = PostLike("artist", "en", "like this post")
    await guard.inspect(screen(photo()), verifier(), "tap")
    assert "different control" in guard.allow(
        ToolCall("wrong", "tap", {"bbox": [0.20, 0.885, 0.24, 0.903]})
    )
    assert "different control" in guard.allow(
        ToolCall("wrong", "tap", {"bbox": [0.31, 0.885, 0.35, 0.903]})
    )
    tap = ToolCall("heart", "tap", {"bbox": list(guard.row.box)})
    assert guard.allow(tap) is None
    await guard.inspect(screen(photo(count="2123")), verifier(), "tap")
    assert not guard.confirmed and guard.allow(tap)
    await guard.inspect(
        screen(photo(filled=True, media=2)), verifier(heart="filled"), "peek"
    )
    assert not guard.confirmed
    await guard.inspect(screen(photo(filled=True)), verifier(heart="filled"), "peek")
    assert guard.confirmed and guard.allow(tap)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("author", "detail", "modal", "source", "age"),
    [
        ("elsewhere", True, None, "camera", 0),
        ("artist", False, None, "camera", 0),
        ("artist", True, "Comments", "camera", 0),
        ("artist", True, "Me gusta", "camera", 0),
        ("artist", True, None, "screenshot", 0),
        ("artist", True, None, "camera", 70),
    ],
)
async def test_modal_author_provenance_age_or_detail_blocks_success(
    author, detail, modal, source, age
):
    guard = PostLike("artist", "en", "like this post")
    await guard.inspect(
        screen(photo(filled=True), modal=modal, source=source, age=age),
        verifier(author, detail, heart="filled"),
        "peek",
    )
    assert not guard.confirmed


@pytest.mark.asyncio
async def test_existing_fill_never_tapped_and_later_post_cannot_inherit_it():
    guard = PostLike("artist", "en", "like this post")
    await guard.inspect(screen(photo(filled=True)), verifier(heart="filled"), "peek")
    assert guard.confirmed and guard.allow(
        ToolCall("heart", "tap", {"bbox": list(guard.row.box)})
    )
    await guard.inspect(screen(photo(filled=True, x=389)), verifier(), "home_screen")
    assert guard.confirmed
    await guard.inspect(screen(photo(filled=True, x=389)), verifier(), "peek")
    assert guard.confirmed
    await guard.inspect(screen(photo()), verifier(), "tap")
    assert not guard.confirmed


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("pixels", "independent", "outcome"),
    [(True, "filled", "done"), (False, "filled", "failed"), (True, "empty", "failed")],
)
async def test_dispatcher_requires_both_camera_fill_and_independent_reading(
    pixels, independent, outcome
):
    from entity.contract.dto import AssistantMessage, FinishReason
    from entity.entity import dispatcher

    locator = NS(
        name="peek",
        input_schema={"type": "object", "properties": {}},
        description="Look",
    )
    snapshot = screen(photo(filled=pixels))
    mcp = NS(call_tool=AsyncMock(return_value=snapshot))
    reports = iter(
        [
            ToolCall("peek", "peek", {}),
            ToolCall(
                "done", "finish_task", {"outcome": "done", "summary": "Verified."}
            ),
        ]
    )

    async def chat(history, tools):
        if tools[0]["name"] == "read_instagram_post":
            choice = ToolCall(
                "inspect",
                "read_instagram_post",
                {"detail": True, "author": "Artist", "heart": independent},
            )
        else:
            choice = next(reports)
        return AssistantMessage("", [choice], FinishReason.TOOL_CALLS)

    provider = NS(chat=chat, aclose=AsyncMock())
    result = await dispatcher._run_available(
        "like this post",
        mcp,
        lambda: provider,
        [locator],
        post_like=PostLike("Artist", "en", "like this post"),
    )
    assert result[0] == outcome
    mcp.call_tool.assert_awaited_once_with("peek", {})


@pytest.mark.asyncio
async def test_double_tap_once_on_clear_media_then_verify_same_post():
    guard = PostLike("artist", "en", "like this post")
    assert guard.allow(
        ToolCall("unverified", "double_tap", {"bbox": [0.45, 0.49, 0.55, 0.53]})
    )
    notice = await guard.inspect(screen(photo()), verifier(), "peek")
    assert "double_tap" in notice
    assert guard.allow(
        ToolCall("counter", "double_tap", {"bbox": [0.20, 0.885, 0.24, 0.903]})
    )
    assert guard.allow(ToolCall("heart", "double_tap", {"bbox": list(guard.row.box)}))
    tap = ToolCall("media", "double_tap", {"bbox": list(guard.media_box)})
    assert guard.allow(tap) is None
    assert guard.allow(tap)
    assert guard.allow(ToolCall("again", "tap", {"bbox": list(guard.row.box)}))
    await guard.inspect(screen(photo(count="2123")), verifier(), "double_tap")
    assert not guard.confirmed and guard.allow(tap)
    await guard.inspect(screen(photo(filled=True)), verifier(heart="filled"), "peek")
    assert guard.confirmed and guard.allow(tap)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("media", "clear"),
    [
        ([], True),
        ([0, 0, 1, 1], True),
        ([0.01, 0.88, 0.97, 0.94], True),
        ([0, 0.18, 0.98, 0.86], False),
    ],
)
async def test_no_double_tap_on_unverified_target(media, clear):
    guard = PostLike("artist", "en", "like this post")
    await guard.inspect(screen(photo()), verifier(media=media, clear=clear), "peek")
    assert not guard.media_box
    assert guard.allow(
        ToolCall("reject", "double_tap", {"bbox": [0.45, 0.49, 0.55, 0.53]})
    )
    assert guard.allow(ToolCall("actual", "tap", {"bbox": list(guard.row.box)})) is None


@pytest.mark.asyncio
async def test_already_liked_photo_never_offers_double_tap():
    guard = PostLike("artist", "en", "like this post")
    notice = await guard.inspect(
        screen(photo(filled=True)), verifier(heart="filled"), "peek"
    )
    assert "double_tap" not in notice and guard.confirmed
    assert guard.allow(
        ToolCall("media", "double_tap", {"bbox": [0.45, 0.49, 0.55, 0.53]})
    )


def _grid_and_details():
    # All six tiles share an author and colour palette. Only the actual artwork
    # identifies which detail was opened when the model's box crosses two rows.
    from entity.entity.safari_navigation import observation

    h, w = 900, 428
    canvas = np.full((h, w, 3), 25, np.uint8)
    boxes, covers = [], []
    for index in range(6):
        rng = np.random.default_rng(100 + index)
        tile = rng.integers(0, 255, (40, 31, 3), dtype=np.uint8)
        tile = cv2.resize(tile, (142, 188), interpolation=cv2.INTER_CUBIC)
        cv2.putText(tile, f"Post {index + 1}", (5, 148), 0, 0.6, (235, 235, 235), 2)
        y, x = 474 + 189 * (index // 3), 143 * (index % 3)
        canvas[y : y + 188, x : x + 142] = tile
        boxes.append((x / w, y / h, (x + 142) / w, (y + 188) / h))
        covers.append(tile)
    labels = observation(grid_photo("artist")).elements
    grid = screen(cv2.imencode(".jpg", canvas)[1].tobytes(), items=labels)

    def detail(index, filled=False):
        frame = cv2.imdecode(
            np.frombuffer(photo(filled=filled), np.uint8), cv2.IMREAD_COLOR
        )
        frame[180:750] = cv2.resize(
            covers[index], (428, 570), interpolation=cv2.INTER_CUBIC
        )
        return screen(cv2.imencode(".jpg", frame)[1].tobytes())

    return grid, boxes, detail


@pytest.mark.parametrize(
    ("words", "expected"),
    [
        ("dale like al post más reciente", True),
        ("dale like a su última publicación", True),
        ("like her newest photo", True),
        ("like the most recent post", True),
        ("like the post and read the latest comment", False),
        ("like the photo", False),
    ],
)
def test_latest_scope(words, expected):
    from entity.entity.instagram_latest import requests_latest

    assert requests_latest(words) is expected


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("badges", "expected_index", "opened", "outcome"),
    [
        (["carousel"] * 6, 0, 0, "done"),
        (["carousel"] * 6, 0, 3, "failed"),
        (["pin", "pin", "pin", "reel", "no_badge", "unclear"], 3, 3, "done"),
        (
            ["pin", "unclear", "reel", "no_badge", "carousel", "carousel"],
            None,
            None,
            "failed",
        ),
        (["pin"] * 6, None, None, "failed"),
        (["carousel"], None, None, "failed"),
    ],
)
async def test_latest_uses_grid_center_and_checks_cover_before_reaction(
    monkeypatch, badges, expected_index, opened, outcome
):
    from entity.common.bbox import center_of
    from entity.contract.dto import AssistantMessage, FinishReason
    from entity.entity import dispatcher, instagram_latest

    grid, boxes, detail = _grid_and_details()
    monkeypatch.setattr(instagram_latest, "first_grid_rows", lambda image: boxes)
    physical = []
    inspections = []

    async def chat(messages, tools):
        name = tools[0]["name"]
        if name == "read_grid_badges":
            inspections.append("badges")
            call = ToolCall("badges", name, {"badges": badges})
        elif name == "read_instagram_post":
            inspections.append("author")
            heart = "filled" if len(physical) == 2 else "empty"
            call = (await verifier(author="artist", heart=heart).chat()).tool_calls[0]
        elif len(physical) == 1:
            call = ToolCall("like", "double_tap", {"bbox": [0.47, 0.49, 0.53, 0.53]})
        else:
            call = ToolCall(
                "done", "finish_task", {"outcome": "done", "summary": "Verified."}
            )
        return AssistantMessage("", [call], FinishReason.TOOL_CALLS)

    async def tool(name, args):
        physical.append(name)
        if len(physical) == 1:
            assert expected_index is not None and name == "tap"
            assert center_of(args["bbox"]) == pytest.approx(
                center_of(boxes[expected_index]), abs=0.00001
            )
            return detail(opened)
        assert opened == expected_index and name == "double_tap" and len(physical) == 2
        return detail(opened, filled=True)

    result = await dispatcher._run_available(
        "dale like al post más reciente",
        NS(call_tool=tool),
        lambda: NS(chat=chat, aclose=AsyncMock()),
        [
            NS(name=n, description=n, input_schema={"type": "object"})
            for n in ("peek", "tap", "double_tap")
        ],
        verified_start=("Artist", grid),
        post_like=PostLike("artist", "es", "dale like al post más reciente"),
    )
    assert result[0] == outcome
    if outcome == "done":
        assert physical == ["tap", "double_tap"] and inspections == [
            "badges",
            "author",
            "author",
        ]
    elif expected_index is None:
        assert physical == [] and inspections == ["badges"]
    else:
        assert physical == ["tap"] and inspections == ["badges"]


@pytest.mark.asyncio
async def test_latest_cannot_inherit_a_filled_heart_without_grid_selection():
    guard = PostLike("artist", "en", "like the newest post")
    model = verifier(heart="filled")
    reason = await guard.inspect(screen(photo(filled=True)), model, "peek")
    assert reason == guard.unverified_cover and not guard.confirmed
    assert guard.allow(ToolCall("like", "tap", {"bbox": list(guard.row.box)}))
    model.chat.assert_not_awaited()
