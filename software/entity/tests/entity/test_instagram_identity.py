import base64
import json
import time
from dataclasses import replace
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import cv2
import numpy as np
import pytest

from entity.common.listing import Element
from entity.contract.decision import DecisionFrame
from entity.contract.observation import (
    COORDINATE_SPACE,
    IDENTITY_TRANSFORM,
    Observation,
)
from entity.core.vision.quality import DARK_NOTE, UNRELIABLE_NOTE
from entity.entity import instagram_identity as identity
from entity.entity import instagram_navigation as nav
from entity.entity.execution_control import bind_execution

URL = "https://api.openai.com/v1/decisions"
HANDLE = "artificialmente.ia"
DARK = f"⚠ camera: {DARK_NOTE} (median 20) — {UNRELIABLE_NOTE}."


def jpeg(text=HANDLE):
    img = np.full((844, 390, 3), 24, np.uint8)
    cv2.putText(img, text, (58, 81), cv2.FONT_HERSHEY_SIMPLEX, 0.61, (238, 238, 238), 2)
    ok, raw = cv2.imencode(".jpg", img)
    assert ok
    return raw.tobytes()


def row(i, word, y):
    return Element(i, "text", word, (0.14, y - 0.014, 0.65, y + 0.014), 0.98)


@pytest.fixture
def view(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-fixture")
    return Observation(
        DecisionFrame("reading", jpeg(), "image/jpeg", 390, 844),
        (
            row(1, HANDLE, 0.085),
            row(2, "artificialmente.ai", 0.35),
            row(3, "@ivanelgrande", 0.41),
        ),
        "camera",
        None,
        time.time(),
        COORDINATE_SPACE,
        IDENTITY_TRANSFORM,
        DARK,
    )


def answer(choice, confidence, screen="native"):
    return {
        "model": "gpt-6-luna",
        "answers": [
            {
                "name": "identity",
                "type": "choice",
                "choice": choice,
                "probabilities": [
                    {
                        "value": k,
                        "probability": confidence
                        if k == choice
                        else (1 - confidence) / 3,
                    }
                    for k in ("exact", "other", "wrong_screen", "unclear")
                ],
            },
            {
                "name": "screen",
                "type": "choice",
                "choice": screen,
                "probabilities": [
                    {"value": name, "probability": float(name == screen)}
                    for name in ("native", "other", "unclear")
                ],
            },
        ],
    }


@pytest.mark.parametrize(
    ("choice", "confidence", "expected"),
    [
        ("exact", 0.98, True),
        ("exact", 0.80, False),
        ("other", 0.99, False),
        ("wrong_screen", 0.99, False),
        ("unclear", 0.99, False),
    ],
)
async def test_decision_reads_current_profile_without_needing_every_counter(
    view, respx_mock, choice, confidence, expected
):
    route = respx_mock.post(URL).respond(200, json=answer(choice, confidence))
    assert await identity.decided_profile(view, HANDLE) is expected
    payload = json.loads(route.calls[0].request.content)
    encoded = payload["input"][0]["content"][1]["image_url"].split(",")[1]
    assert base64.b64decode(encoded) == view.frame.data
    assert "ivanelgrande" not in json.dumps(payload)
    assert "artificialmente.ai" not in json.dumps(payload)
    assert payload["questions"][0]["type"] == "choice"
    assert [question["name"] for question in payload["questions"]] == [
        "identity",
        "screen",
    ]


async def test_exact_title_in_wrong_ui_does_not_confirm_profile(view, respx_mock):
    respx_mock.post(URL).respond(200, json=answer("exact", 1, screen="other"))
    assert not await identity.decided_profile(view, HANDLE)


@pytest.mark.parametrize(
    "fault",
    [
        "stale",
        "screenshot",
        "blur",
        "blank",
        "dialog",
        "browser",
        "bio",
        "other_account",
    ],
)
async def test_wrong_source_stale_unreadable_and_other_titles_never_certify(
    view, respx_mock, monkeypatch, fault
):
    requested = HANDLE
    reader = NS(read=lambda _img: [NS(text=HANDLE, confidence=0.96)])
    monkeypatch.setattr(nav, "_home_ocr_reader", lambda: reader)
    if fault == "stale":
        view = replace(view, observed_after=time.time() - 65)
    elif fault == "screenshot":
        view = replace(view, source="screenshot")
    elif fault == "blur":
        view = replace(view, quality_warning="blurry camera")
    elif fault == "blank":
        view = replace(view, frame=replace(view.frame, data=jpeg("")))
    elif fault == "dialog":
        view = replace(view, elements=(*view.elements, row(4, "Cancel", 0.52)))
    elif fault == "browser":
        view = replace(view, elements=(*view.elements, row(4, "instagram.com", 0.83)))
    elif fault == "bio":
        requested = "ivanelgrande"
    else:
        requested = "artificialmente"
    assert not await identity.decided_profile(view, requested)
    assert not respx_mock.calls


async def test_partial_or_absent_title_is_read_from_its_own_crop(
    view, monkeypatch, respx_mock
):
    view = replace(view, elements=(row(0, "artificial", 0.085), row(1, HANDLE, 0.35)))
    reader = Mock()
    reader.read.return_value = [NS(text=HANDLE, confidence=0.974)]
    monkeypatch.setattr(nav, "_home_ocr_reader", lambda: reader)
    route = respx_mock.post(URL).respond(200, json=answer("exact", 1))
    assert await identity.decided_profile(view, HANDLE)
    cropped = reader.read.call_args.args[0]
    assert cropped.shape[0] < cropped.shape[1] / 2
    assert route.called


async def test_when_ocr_fails_transcription_sees_only_title_pixels(
    view, monkeypatch, respx_mock
):
    view = replace(view, elements=())
    monkeypatch.setattr(nav, "_home_ocr_reader", lambda: NS(read=lambda _: []))
    reader = NS(
        generate_structured=AsyncMock(return_value=NS(value=HANDLE)), aclose=AsyncMock()
    )
    monkeypatch.setattr("entity.entity.dispatcher.configured_provider", lambda: reader)
    route = respx_mock.post(URL).respond(200, json=answer("exact", 1))
    assert await identity.decided_profile(view, HANDLE)
    messages = reader.generate_structured.call_args.args[0]
    assert HANDLE not in messages[0].content
    blocks = messages[1].content
    assert len(blocks) == 1 and blocks[0].media_type == "image/png"
    assert route.called and reader.aclose.await_count == 1


async def test_receipt_requires_same_task_acquisition_and_live_age(view, respx_mock):
    route = respx_mock.post(URL).respond(200, json=answer("exact", 1))
    tasks = NS(
        camera_feed=NS(final_action_image=lambda *_: view.frame.data),
        checkpoint=AsyncMock(),
    )
    with bind_execution(tasks, 11):
        assert await identity.decided_profile(view, HANDLE)
        assert await identity.decided_profile(view, HANDLE)
        assert await identity.decided_profile(
            replace(view, frame=replace(view.frame, id="fresh")), HANDLE
        )
        assert not await identity.decided_profile(
            replace(view, observed_after=time.time() - 60), HANDLE
        )
    with bind_execution(tasks, 12):
        assert await identity.decided_profile(view, HANDLE)
    assert route.call_count == 3


@pytest.mark.parametrize("allowed", [True, False])
async def test_profilegram_requires_decisions_even_on_clear_locally_verified_destination(
    view, monkeypatch, allowed
):
    view = replace(view, quality_warning=None)
    reply = NS(is_error=False, content=[])
    call = AsyncMock(return_value=reply)
    factory = Mock(
        side_effect=AssertionError("a generic reading cannot override Decisions")
    )
    phone = nav.ProfileScreen(True, factory, call, set())
    phone.result = reply
    original = Mock(return_value={"screen": "destination", "username": HANDLE})
    decision = AsyncMock(return_value=allowed)
    monkeypatch.setattr(nav, "_native_profile", original)
    monkeypatch.setattr(nav, "observation", lambda _reply: view)
    monkeypatch.setattr(nav, "decided_profile", decision)
    result, reason = await phone.confirm_profile_destination(HANDLE, "unconfirmed")
    assert (result is reply) == allowed
    assert decision.await_count == (1 if allowed else 3)
    original.assert_not_called()
    factory.assert_not_called()
    if not allowed:
        assert reason == "unconfirmed"


async def test_model_reports_destination_instead_of_real_opening_consent_cannot_bypass_decision(
    view, monkeypatch
):
    view = replace(
        view, quality_warning=None, elements=(*view.elements, row(4, "Open", 0.72))
    )
    reply = NS(is_error=False, content=[])
    reader = NS(
        generate_structured=AsyncMock(
            return_value=NS(
                value={"screen": "destination", "username": HANDLE}, failure=None
            )
        )
    )
    phone = nav.ProfileScreen(
        True, lambda: reader, AsyncMock(return_value=reply), set()
    )
    phone.result = reply
    monkeypatch.setattr(nav, "observation", lambda _reply: view)
    monkeypatch.setattr(nav, "decided_profile", AsyncMock(return_value=False))
    assert await phone.confirm_profile_destination(HANDLE, "unconfirmed") == (
        None,
        "unconfirmed",
    )
    assert reader.generate_structured.await_count == 3


@pytest.mark.parametrize(
    ("first_prompt", "second_prompt", "delay", "revision", "expected"),
    [
        (False, False, 2, "saved", False),
        (True, False, 2, "saved", False),
        (True, True, 0, "saved", False),
        (True, True, 2, "newer", False),
        (True, True, 2, "saved", True),
    ],
)
async def test_replayed_input_memory_requires_fresh_positive_proof_of_stuck_prompt(
    monkeypatch, first_prompt, second_prompt, delay, revision, expected
):
    from entity.entity import profile_input_memory as memory

    reply = NS(
        is_error=False,
        structured_content={"status": "submitted", "moved": True, "revision": "saved"},
        content=[NS(type="image")],
    )
    second = NS(is_error=False)
    call = AsyncMock(side_effect=[reply, second])
    phone = nav.ProfileScreen(True, Mock(), call, set())
    monkeypatch.setattr(
        phone,
        "confirm_profile_destination",
        AsyncMock(return_value=(None, "unconfirmed")),
    )

    def snapshot(received):
        if received is reply:
            return NS(observed_after=100, is_prompt=first_prompt)
        assert received is second
        return NS(observed_after=100 + delay, is_prompt=second_prompt)

    monkeypatch.setattr(nav, "observation", snapshot)
    monkeypatch.setattr(nav, "_still_in_profile_prompt", lambda v, _u: v.is_prompt)
    saved = NS(revision=revision)
    monkeypatch.setattr(memory, "load_profile_input", lambda: saved)
    discard = Mock()
    monkeypatch.setattr(memory, "forget_profile_input", discard)
    assert await phone.replay_profilegram(HANDLE, "unconfirmed") == (
        None,
        "unconfirmed",
    )
    assert discard.called == expected
    if expected:
        discard.assert_called_once_with(saved)
    assert [c.args[0] for c in call.await_args_list] == (
        ["entity_replay_profilegram", "peek"]
        if first_prompt
        else ["entity_replay_profilegram"]
    )


async def test_native_single_app_opening_sheet_then_decision_on_profile(
    view, monkeypatch
):
    phrase = "Allow “Entity Instagram” to open “Instagram”?"
    sheet = replace(
        view,
        quality_warning=None,
        elements=(
            row(0, phrase, 0.34),
            row(1, "Allow Once", 0.50),
            row(2, "Don’t Allow", 0.55),
        ),
    )
    native = replace(view, quality_warning=None)
    first, second = NS(is_error=False), NS(is_error=False)
    call = AsyncMock(return_value=second)
    reader = NS(
        generate_structured=AsyncMock(
            return_value=NS(
                value={"screen": "open_instagram", "evidence": phrase}, failure=None
            )
        )
    )
    phone = nav.ProfileScreen(True, lambda: reader, call, set())
    phone.result = first
    monkeypatch.setattr(
        nav, "observation", lambda result: sheet if result is first else native
    )
    decision = AsyncMock(side_effect=[False, True])
    monkeypatch.setattr(nav, "decided_profile", decision)
    result, _ = await phone.confirm_profile_destination(HANDLE, "unconfirmed")
    assert result is second
    call.assert_awaited_once_with("tap", {"bbox": list(sheet.elements[1].bbox)})
    assert decision.await_count == 2
