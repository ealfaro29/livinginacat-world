import base64
import time
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import cv2
import numpy as np
import pytest
from test_instagram_follow import _DARK_NOTICE, reader

from entity.common import config
from entity.common.listing import Element, format_elements
from entity.contract.observation import OBSERVATION_META, view_metadata
from entity.entity import dispatcher, instagram_unfollow
from entity.entity.instagram import instagram_profile_request, unfollows_current_profile
from entity.entity.safari_navigation import camera_observation

USER = "tbnalfaro"
COMMAND = f"go to @{USER} on instagram and unfollow"


def photo(rows, *, source="camera", age=0, warning=None, blank=None, blur=False):
    image = np.full((844, 390, 3), 45, dtype=np.uint8)
    elements = []
    for i, (text, x, y) in enumerate(rows):
        box = (x - 0.065, y - 0.009, x + 0.065, y + 0.009)
        elements.append(Element(i, "text", text, box, 0.99))
        cv2.putText(
            image,
            text,
            (round(390 * box[0]), round(844 * box[3])),
            0,
            0.6,
            (225, 225, 225),
            1,
        )
    if blank is not None:
        a, b, c, d = elements[blank].bbox
        image[
            round(b * 844) : round(d * 844) + 1, round(a * 390) : round(c * 390) + 1
        ] = 45
    if blur:
        image = cv2.GaussianBlur(image, (27, 27), 6)
    data = cv2.imencode(".jpg", image)[1].tobytes()
    listing = format_elements(elements)
    meta = view_metadata(
        data,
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
                mime_type="image/jpeg",
                data=base64.b64encode(data).decode(),
                meta={OBSERVATION_META: meta},
            ),
            NS(type="text", text=listing),
        ],
    )


def profile(label, handle=USER):
    return photo(
        [
            (handle, 0.48, 0.078),
            ("Posts", 0.33, 0.24),
            ("Followers", 0.56, 0.24),
            ("Following", 0.80, 0.24),
            (label, 0.22, 0.43),
            ("Message", 0.69, 0.43),
        ]
    )


def menu_rows(handle=USER, *, es=False):
    return [
        (handle, 0.5, 0.53),
        ("Silenciar" if es else "Mute", 0.21, 0.65),
        ("Restringir" if es else "Restrict", 0.21, 0.71),
        ("Dejar de seguir" if es else "Unfollow", 0.21, 0.80),
    ]


def dialog_rows(handle=USER, *, es=False):
    return [
        (f"¿Dejar de seguir a @{handle}?" if es else f"Unfollow @{handle}?", 0.5, 0.49),
        ("Dejar de seguir" if es else "Unfollow", 0.5, 0.57),
        ("Cancelar" if es else "Cancel", 0.5, 0.63),
    ]


async def run(monkeypatch, start, phone, command=COMMAND):
    monkeypatch.setattr(config.CONFIG.decision, "verify_instagram_profile", False)
    route = AsyncMock(return_value=(start, "ProfileGram"))
    generic = AsyncMock(side_effect=AssertionError("Unfollow must not delegate"))
    monkeypatch.setattr(dispatcher, "open_instagram_profile", route)
    monkeypatch.setattr(dispatcher, "_run_available", generic)
    provider = reader()
    result = await dispatcher.run_request(
        command,
        NS(list_tools=AsyncMock(return_value=[]), call_tool=phone),
        lambda: provider,
    )
    generic.assert_not_called()
    return result, route


@pytest.mark.parametrize(
    "command",
    [
        COMMAND,
        "Unfollow @tbnalfaro on Instagram",
        "Please unfollow @tbnalfaro",
        "Abrí @tbnalfaro en Instagram y dejá de seguirlo",
        "Deja de seguir a @tbnalfaro en Instagram",
        "go to @tbnalfaro and unfollow",
        "unfollow @tbnalfaro and return to Home",
        "abre @tbnalfaro en instagram y deja de seguir la cuenta y volvé a Inicio",
    ],
)
def test_affirmative_grammar_for_one_account(command):
    req = instagram_profile_request(command)
    assert req.username == USER and unfollows_current_profile(
        req.continuation, req.username
    )


@pytest.mark.parametrize(
    "command",
    [
        f"don't unfollow @{USER} on Instagram",
        f"No dejes de seguir a @{USER} en Instagram",
        f"go to @{USER} on instagram and unfollow if they are public",
        f"unfollow @{USER} and @someone on Instagram",
        "unfollow on Instagram?",
    ],
)
async def test_ambiguous_instruction_never_reaches_generic_or_phone(
    monkeypatch, command
):
    phone = AsyncMock(side_effect=AssertionError())
    (status, _), route = await run(monkeypatch, None, phone, command)
    assert status == "failed"
    phone.assert_not_called()
    route.assert_not_called()


@pytest.mark.parametrize(("es", "confirmation"), [(False, False), (True, True)])
async def test_159_through_dedicated_stages_and_fresh_same_account_proof(
    monkeypatch, es, confirmation
):
    expected = [(0.22, 0.43), (0.21, 0.80)] + ([(0.5, 0.57)] if confirmation else [])
    shots = (
        [lambda: photo(menu_rows(es=es))]
        + ([lambda: photo(dialog_rows(es=es))] if confirmation else [])
        + [lambda: profile("Seguir" if es else "Follow")]
    )

    async def tap(name, args):
        assert name == "tap"
        x1, y1, x2, y2 = args["bbox"]
        assert ((x1 + x2) / 2, (y1 + y2) / 2) == pytest.approx(expected.pop(0))
        return shots.pop(0)()

    (status, summary), route = await run(
        monkeypatch,
        profile("Siguiendo" if es else "Following"),
        AsyncMock(side_effect=tap),
        "Dejá de seguir a @tbnalfaro en Instagram" if es else COMMAND,
    )
    assert status == "done" and USER in summary and not expected and not shots
    assert route.await_args.args[0].username == USER


@pytest.mark.parametrize(
    ("label", "status"), [("Follow", "done"), ("Solicitado", "failed")]
)
async def test_idempotent_or_pending_requested_untouched(monkeypatch, label, status):
    phone = AsyncMock(side_effect=AssertionError())
    result, _ = await run(monkeypatch, profile(label), phone)
    assert result[0] == status
    phone.assert_not_awaited()


@pytest.mark.parametrize(
    "bad",
    [
        "wrong_sheet",
        "wrong_title",
        "duplicate",
        "lone_label",
        "wrong_question",
        "wrong_source",
        "stale",
        "blurry",
    ],
)
async def test_unsafe_sheet_never_taps_any_menu_option(monkeypatch, bad):
    def bad_sheet():
        rows = menu_rows("tbnalfaro.ia" if bad == "wrong_sheet" else USER)
        if bad == "wrong_title":
            rows.insert(0, ("tbnalfaro.ia", 0.48, 0.078))
        if bad == "duplicate":
            rows.append(("Unfollow", 0.22, 0.67))
        if bad == "lone_label":
            rows = rows[:1] + rows[-1:]
        if bad == "wrong_question":
            rows = dialog_rows("tbnalfaro.ia")
        return photo(
            rows,
            source="screenshot" if bad == "wrong_source" else "camera",
            age=60 if bad == "stale" else 0,
            warning="blur" if bad == "blurry" else None,
        )

    phone = AsyncMock(side_effect=lambda *args: bad_sheet())
    result, _ = await run(monkeypatch, profile("Following"), phone)
    assert (
        result[0] == "failed"
        and [c.args[0] for c in phone.await_args_list].count("tap") == 1
    )


@pytest.mark.parametrize(
    "outcome", ["stale", "wrong_account", "no_change", "lost_reply_after_success"]
)
async def test_never_replays_a_menu_tap_even_after_a_lost_ack(monkeypatch, outcome):
    taps = 0

    async def react(name, args):
        nonlocal taps
        if name == "tap":
            taps += 1
            if taps == 1:
                return photo(menu_rows())
            assert taps == 2
            raise OSError("lost reply after contact")
        assert name == "peek"
        if outcome == "stale":
            return stale
        if outcome == "wrong_account":
            return profile("Follow", "someone.else")
        return profile(
            "Follow" if outcome == "lost_reply_after_success" else "Following"
        )

    stale = profile("Follow")
    result, _ = await run(
        monkeypatch, profile("Following"), AsyncMock(side_effect=react)
    )
    assert (
        result[0] == ("done" if outcome == "lost_reply_after_success" else "failed")
        and taps == 2
    )


def test_literal_handle_with_punctuation_on_relationship_sheets():
    for rows, state in [
        (menu_rows("A_b.c"), "menu"),
        (dialog_rows("A_b.c", es=True), "confirm"),
    ]:
        view = camera_observation(photo(rows))
        assert instagram_unfollow._sheet_control(view, "a_b.c")[0] == state
        assert instagram_unfollow._sheet_control(view, "a_bxc") is None


async def test_negative_decision_overrides_a_readable_following_label(monkeypatch):
    monkeypatch.setattr(config.CONFIG.decision, "verify_instagram_profile", True)
    verdict = AsyncMock(return_value=False)
    monkeypatch.setattr(instagram_unfollow, "decided_profile", verdict)
    first = profile("Following")
    phone = AsyncMock(return_value=first)
    result, _ = await instagram_unfollow.unfollow_profile(
        first, NS(language="en", username=USER), phone, reader
    )
    assert result is None and verdict.await_count == 3
    assert all(c.args[0] == "peek" for c in phone.await_args_list)


@pytest.mark.parametrize("dialog", [False, True])
@pytest.mark.parametrize(
    "defect",
    [
        None,
        "blank_title",
        "blank_action",
        "blur",
        "overlay",
        "extra_warning",
        "signature",
    ],
)
def test_dark_sheet_needs_legible_owner_action_and_native_anchors(dialog, defect):
    rows = dialog_rows() if dialog else menu_rows()
    if defect == "overlay":
        rows.append(("Report", 0.50, 0.71))
    if defect == "signature":
        rows = [row for row in rows if row[0] not in {"Restrict", "Cancel"}]
    warning = _DARK_NOTICE + (" extra issue" if defect == "extra_warning" else "")
    raw = photo(
        rows,
        warning=warning,
        blur=defect == "blur",
        blank=0
        if defect == "blank_title"
        else (1 if dialog else 3)
        if defect == "blank_action"
        else None,
    )
    result = instagram_unfollow._sheet_control(camera_observation(raw), USER)
    if defect is None:
        assert result and result[0] == ("confirm" if dialog else "menu")
    else:
        assert result is None


@pytest.mark.parametrize(
    ("verdict", "accepted"),
    [
        ("positive", True),
        ("wrong_title", False),
        ("wrong_label", False),
        ("low_score", False),
        ("timeout", False),
        ("disabled", False),
    ],
)
async def test_glared_last_menu_row_needs_visual_owner_and_literal_label(
    monkeypatch, verdict, accepted
):
    monkeypatch.setattr(
        config.CONFIG.decision, "verify_instagram_profile", verdict != "disabled"
    )
    rows = menu_rows()
    rows[-1] = ("Onfollow", *rows[-1][1:])
    view = camera_observation(photo(rows, warning=_DARK_NOTICE))

    async def evaluate(request, *, deadline):
        assert deadline > 0
        panel = request.context.frame
        assert panel.media_type == "image/png" and panel.id == view.frame.id + "-menu"
        assert panel.data != view.frame.data
        owner, label = request.questions
        assert (
            owner.id == "owner"
            and label.id == "label"
            and USER in owner.candidates[0].description
        )
        label_box = request.context.ocr[0].bbox
        assert 0.5 < label_box[0] < label_box[2] <= 1
        assert 0.65 < label_box[1] < label_box[3] <= 1
        image = cv2.imdecode(np.frombuffer(panel.data, np.uint8), cv2.IMREAD_COLOR)

        def pixels(im, box):
            h, w = im.shape[:2]
            a, b, c, d = box
            return im[round(b * h) : round(d * h), round(a * w) : round(c * w)]

        full = cv2.imdecode(np.frombuffer(view.frame.data, np.uint8), cv2.IMREAD_COLOR)
        actual = pixels(full, view.ocr[-1].bbox)
        enlarged = pixels(image, label_box)
        assert enlarged.shape[1] > actual.shape[1] * 2
        resized = cv2.resize(
            enlarged, (actual.shape[1], actual.shape[0]), interpolation=cv2.INTER_AREA
        )
        assert np.corrcoef(actual.ravel(), resized.ravel())[0, 1] > 0.85
        if verdict == "timeout":
            raise TimeoutError
        return NS(
            answers={
                "owner": NS(
                    selected_id="other" if verdict == "wrong_title" else "match",
                    probabilities={"match": 0.99},
                ),
                "label": NS(
                    selected_id="other" if verdict == "wrong_label" else "unfollow",
                    probabilities={
                        "unfollow": 0.80 if verdict == "low_score" else 0.99
                    },
                ),
            }
        )

    provider = NS(evaluate=AsyncMock(side_effect=evaluate), aclose=AsyncMock())
    monkeypatch.setattr(
        instagram_unfollow, "make_decision_provider", lambda *a, **kw: provider
    )
    assert bool(await instagram_unfollow._read(view, USER, None, "opened")) == accepted
    assert provider.evaluate.await_count == (0 if verdict == "disabled" else 1)
    assert provider.aclose.await_count == provider.evaluate.await_count


@pytest.mark.parametrize(
    "case",
    [
        "other_word",
        "not_last",
        "wrong_owner",
        "no_options",
        "duplicate",
        "cancel",
        "private_confirm",
        "previous_stage",
        "next_stage",
        "foreign_dialog",
    ],
)
async def test_other_unverified_menu_rows_never_request_an_unfollow_decision(
    monkeypatch, case
):
    rows = dialog_rows() if case == "private_confirm" else menu_rows()
    idx = 1 if case == "private_confirm" else -1
    rows[idx] = ("Bnfollow" if case == "other_word" else "Onfollow", *rows[idx][1:])
    if case == "not_last":
        rows.append(("Another option", 0.25, 0.88))
    if case == "foreign_dialog":
        rows.append(("Report", 0.5, 0.63))
    if case == "wrong_owner":
        rows[0] = ("other", *rows[0][1:])
    if case == "no_options":
        rows = rows[:1] + rows[-1:]
    if case == "duplicate":
        rows.append(("Unfollow", 0.15, 0.75))
    if case == "cancel":
        rows.append(("Cancel", 0.5, 0.89))
    view = camera_observation(photo(rows))
    decide = AsyncMock(side_effect=AssertionError("No eligible target"))
    monkeypatch.setattr(instagram_unfollow, "_decided_menu_target", decide)
    monkeypatch.setattr(
        instagram_unfollow, "decided_profile", AsyncMock(return_value=False)
    )
    assert (
        await instagram_unfollow._read(
            view,
            USER,
            None,
            "start"
            if case == "previous_stage"
            else "selected"
            if case == "next_stage"
            else "opened",
        )
        is None
    )
    decide.assert_not_awaited()
