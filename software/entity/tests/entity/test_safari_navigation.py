import asyncio

import pytest
from board_phone import Phone

from entity.contract.observation import OBSERVATION_META
from entity.entity import dispatcher
from entity.entity.execution_control import TaskStopped
from entity.entity.safari_navigation import same_destination

BOARD = ["Actions", "Open URL in Safari", "URL ready", "Take screenshot"]
BRIDGE = ["Alfonsito", "Waiting", "Photos", "Actions"]
HOME = ["SearchGram", "ProfileGram", "Alfonsito", "Safari"]
LAND = [
    "Example Domain",
    "This domain is for use in illustrative examples.",
    "example.org",
]
URL = "https://example.org"
DEST = {"screen": "destination", "address": "example.org", "evidence": "Example Domain"}


def run(phone, instruction="Open https://example.org in Safari"):
    return asyncio.run(dispatcher.run_request(instruction, phone, lambda: phone))


def test_english_home_to_confirmed_destination(observation_blocks):
    phone = Phone(
        observation_blocks,
        [["Privacy Report"], HOME, BRIDGE, BOARD, LAND],
        [{"screen": "app"}, DEST],
    )
    assert run(phone)[0] == "done"
    assert phone.touches == ["Alfonsito", "Actions", "Open URL in Safari"]
    assert phone.queries == ["peek", "home_screen", "tap", "tap", "tap"]
    assert phone.closed


def test_spanish_uses_visible_board_and_single_exact_ios_confirmation(
    observation_blocks,
):
    phone = Phone(
        observation_blocks,
        [
            ["Acciones", "Abrir URL en Safari", "URL preparada"],
            ["¿Abrir esta página en Atajos?", "Cancelar", "Abrir"],
            LAND,
        ],
        [
            {"screen": "open_shortcuts", "evidence": "¿Abrir esta página en Atajos?"},
            DEST,
        ],
    )
    state, summary = run(phone, "Abrí https://example.org en Safari")
    assert (state, "Verifiqué" in summary) == ("done", True)
    assert phone.touches == ["Abrir URL en Safari", "Abrir"]


@pytest.mark.parametrize(
    "status",
    ["Enter URL manually", "Checking for a URL…", "La URL ya no está preparada", ""],
)
def test_never_launch_without_ready_in_same_frame(observation_blocks, status):
    phone = Phone(
        observation_blocks,
        [["Actions", "Open URL in Safari", status] if status else BOARD[:2]],
    )
    assert run(phone)[0] == "failed"
    assert not phone.touches
    assert "send_to_clipboard" not in phone.queries


@pytest.mark.parametrize(
    ("screen", "why"),
    [
        (["Error code 502", "Bad gateway", "example.org"], "502"),
        (["Shortcut not found"], "missing"),
    ],
)
def test_error_page_and_missing_shortcut_are_failures_without_retry(
    observation_blocks, screen, why
):
    phone = Phone(observation_blocks, [BOARD, screen])
    state, summary = run(phone)
    assert state == "failed" and why in summary.lower()
    assert phone.touches == ["Open URL in Safari"]


def test_never_replay_launch_when_board_remains_on_screen(observation_blocks):
    phone = Phone(observation_blocks, [BOARD, BOARD])
    assert run(phone)[0] == "failed"
    assert phone.touches == ["Open URL in Safari"]
    assert phone.queries.count("peek") == 3


@pytest.mark.parametrize(
    "address", ["example.org", "example.org/other", "example.org.evil.test/docs"]
)
def test_deep_link_requires_actual_requested_address(observation_blocks, address):
    phone = Phone(observation_blocks, [BOARD, LAND], [DEST | {"address": address}])
    assert run(phone, "Open https://example.org/docs in Safari")[0] == "failed"
    assert phone.touches == ["Open URL in Safari"]


def test_webpage_open_button_does_not_accept_data_permission(observation_blocks):
    phone = Phone(
        observation_blocks,
        [BOARD, ["“Shortcuts” Would Like to Access Photos", "Open"]],
        [{"screen": "open_shortcuts", "evidence": "Open in Shortcuts?"}],
    )
    assert run(phone)[0] == "failed"
    assert phone.touches == ["Open URL in Safari"]


def test_native_confirmation_over_visible_board_and_distinct_safari_sheet(
    observation_blocks,
):
    phone = Phone(
        observation_blocks,
        [
            BOARD,
            [*BOARD, "Open this page in Shortcuts?", "Cancel", "Open"],
            ["Open this page in Safari?", "Cancel", "Open"],
            LAND,
        ],
        [
            {"screen": "open_shortcuts", "evidence": "Open this page in Shortcuts?"},
            {"screen": "open_safari", "evidence": "Open this page in Safari?"},
            DEST,
        ],
    )
    assert run(phone)[0] == "done"
    assert phone.touches == ["Open URL in Safari", "Open", "Open"]


def test_visual_report_alone_cannot_invent_destination(observation_blocks):
    phone = Phone(
        observation_blocks,
        [BOARD, ["Unrelated page", "other.test"]],
        [DEST, DEST, DEST],
    )
    assert run(phone)[0] == "failed"
    assert phone.touches == ["Open URL in Safari"]


def test_ignores_unbound_image_and_duplicate_title(observation_blocks):
    phone = Phone(observation_blocks, [BOARD + ["Open URL in Safari"]])
    assert run(phone)[0] == "failed"
    assert not phone.touches

    def stale():
        reply = Phone.view(phone)
        reply.content[0].meta[OBSERVATION_META]["observed_after"] -= 100
        return reply

    phone.frames = [BOARD]
    phone.view = stale
    assert run(phone)[0] == "failed"
    assert not phone.touches


def test_operator_stop_after_launch_does_not_replay(observation_blocks, monkeypatch):
    phone = Phone(observation_blocks, [BOARD, LAND])

    async def gate():
        if phone.touches:
            raise TaskStopped()

    monkeypatch.setattr(dispatcher, "checkpoint", gate)
    with pytest.raises(TaskStopped):
        run(phone)
    assert phone.touches == ["Open URL in Safari"]


@pytest.mark.parametrize(
    ("seen", "expected"),
    [
        ("www.example.org/docs?a=1#item", True),
        ("example.org/docs?a=2#item", False),
        ("example.org/docs?a=1", False),
        ("example.org@other.test/docs?a=1#item", False),
        ("example.org:0/docs?a=1#item", False),
    ],
)
def test_url_matching_preserves_page_identity(seen, expected):
    assert same_destination(seen, "https://example.org/docs?a=1#item") is expected
