import asyncio
import json

import pytest

from entity.common import config
from entity.contract.decision import DecisionFrame
from entity.entity.home_decision import classify_home_frame

DECISIONS_URL = "https://api.openai.com/v1/decisions"


@pytest.fixture
def frame(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-fixture")
    monkeypatch.setattr(config.CONFIG.decision, "verify_home", True)
    # Image decoding in the dispatcher has its own tests.
    return DecisionFrame("capture-id", b"encoded-frame", "image/jpeg", 8, 16)


@pytest.mark.parametrize(
    "status,probabilities,expected",
    [
        (200, [0.99, 0.00, 0.00, 0.01], "home"),
        (200, [0.60, 0.30, 0.09, 0.01], "unclear"),
        (200, None, "unclear"),
        (403, None, None),
        (503, None, None),
    ],
)
def test_luna_reads_one_frame_within_its_deadline(
    frame, respx_mock, status, probabilities, expected
):
    pages = ["home", "app", "dialog", "unclear"]
    answer = {"type": "choice", "name": "screen", "choice": "home"}
    if probabilities:
        answer["probabilities"] = [
            {"value": page, "probability": probability}
            for page, probability in zip(pages, probabilities, strict=True)
        ]
    route = respx_mock.post(DECISIONS_URL).respond(
        status, json={"model": "gpt-6-luna", "answers": [answer]}
    )
    assert asyncio.run(classify_home_frame(frame)) == expected
    assert route.call_count == 1
    sent = json.loads(route.calls[0].request.content)
    assert sent["model"] == "gpt-6-luna"
    assert [entry["value"] for entry in sent["questions"][0]["choices"]] == pages
    assert sent["input"][0]["content"][1]["type"] == "input_image"


def test_disabled_home_decisions_stay_local(frame, monkeypatch, respx_mock):
    monkeypatch.setattr(config.CONFIG.decision, "verify_home", False)
    assert asyncio.run(classify_home_frame(frame)) is None
    assert not respx_mock.calls
