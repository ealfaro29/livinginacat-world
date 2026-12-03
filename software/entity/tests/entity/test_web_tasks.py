import asyncio
import base64
import json
import sqlite3
import time
from io import BytesIO
from types import SimpleNamespace as NS

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from PIL import Image

from entity.common import config
from entity.common.listing import LISTING_HEADER
from entity.common.provider_errors import ProviderConfigurationError
from entity.contract.dto import AssistantMessage, ToolCall
from entity.entity import dispatcher
from entity.entity.dispatcher import _home_language, run_next, run_request
from entity.entity.tasks import QueueError, Tasks


@pytest.fixture(autouse=True)
def local_operator_tests(monkeypatch):
    # Tests using simulated tools and chat must never send a frame to a live API.
    monkeypatch.setattr(config.CONFIG.decision, "verify_home", False)


def test_upgrade_order_schedule_and_replay(tmp_path):
    path = tmp_path / "tasks.db"
    with sqlite3.connect(path) as db:
        db.execute(
            "CREATE TABLE tasks(id INTEGER PRIMARY KEY,request_id TEXT UNIQUE,title TEXT,state TEXT DEFAULT 'queued',finished_at INTEGER)"
        )
        db.execute("INSERT INTO tasks VALUES(6,'old','Antes','done',14)")
    q = Tasks(path)
    future = int(time.time()) + 3600
    a = q.submit("Mañana", "req_later", future)
    b = q.submit("Ahora", "req_today")
    c = q.submit("Otra", "req_other")
    assert q.submit("Ahora", "req_today") == b
    with pytest.raises(QueueError):
        q.submit("Otro texto", "req_today")
    q.move(c, b, "up")
    q.move(c, b, "up")
    assert [row["id"] for row in Tasks(path).snapshot()["queue"]] == [a, c, b]
    q.remove_waiting(b)
    assert q.claim_due()["id"] == c
    assert q.claim_due() is None
    with pytest.raises(QueueError):
        q.remove_waiting(c)
    with pytest.raises(ToolError):
        asyncio.run(q.finish(c, "done"))
    q.recover()
    assert q.claim_due() is None
    with sqlite3.connect(path) as db:
        assert db.execute(
            "SELECT id,title,state,finished_at FROM tasks WHERE id=6"
        ).fetchone() == (6, "Antes", "done", 14)
        db.execute("UPDATE tasks SET run_at=1 WHERE id=?", (a,))
    assert q.claim_due()["id"] == a


def test_runner_uses_configured_tool_contract_and_lease(tmp_path):
    q = Tasks(tmp_path / "tasks")
    ident = q.submit("Leé la pantalla", "read_only_1")
    rig = NS(ready=False, hardware_ready=True, calibration=NS(precision_verified=True))
    ran = []

    @q.track
    async def peek():
        ran.append("peek")

    class MCP:
        async def list_tools(self):
            return [
                NS(name=name, description="t", input_schema={})
                for name in ("peek", "entity_enqueue")
            ]

        async def call_tool(self, name, arguments):
            if name == "entity_home_fast":
                return NS(
                    is_error=False,
                    structured_content={"status": "done", "moved": False},
                )
            await peek()
            return NS(content=[NS(type="text", text="72")], is_error=False)

    class Provider:
        async def chat(self, history, tools):
            assert {t["name"] for t in tools} == {"peek", "finish_task"}
            fn = (
                ToolCall("one", "peek", {})
                if len(history) == 2
                else ToolCall(
                    "two", "finish_task", {"outcome": "done", "summary": "72"}
                )
            )
            return AssistantMessage("", [fn], "tool_use")

        async def aclose(self):
            ran.append("closed")

    async def work(text, mcp):
        return await run_request(text, mcp, Provider)

    async def check():
        assert not await run_next(q, rig, MCP(), work)
        rig.ready = True
        assert await run_next(q, rig, MCP(), work)
        assert not await run_next(q, rig, MCP(), work)

    asyncio.run(check())
    last = q.snapshot(operator=True)["last"]
    assert (last["id"], last["state"], last["result"]) == (ident, "done", "72")
    assert ran == ["peek", "closed"]


def test_clients_cannot_borrow_web_lease(tmp_path):
    q = Tasks(tmp_path / "tasks")
    tid = q.submit("tarea", "web_lease")
    q.claim_due()

    @q.track
    async def tap():
        return "ok"

    async def check():
        with pytest.raises(ToolError):
            await tap()
        with pytest.raises(ToolError):
            await q.start(tid)
        with q.executing_web(tid):
            assert await tap() == "ok"

    asyncio.run(check())


@pytest.mark.parametrize(
    ("instruction", "language"),
    [
        ("Volver a Inicio", "es"),
        ("Volvé a Home y esperá.", "es"),
        ("Volvé a la pantalla de Inicio del iPhone", "es"),
        (" Go  HOME and wait! ", "en"),
        ("Return to Home", "en"),
        ("Volvé a Inicio y abrí Fotos", None),
        ("¿Volver a Inicio?", None),
        ("Do not go Home", None),
        ("Go Home, then share", None),
    ],
)
def test_fast_home_matches_only_a_standalone_command(instruction, language):
    assert _home_language(instruction) == language


class HomeMCP:
    def __init__(self, report):
        self.report = report
        self.calls = []

    async def list_tools(self):
        return [
            NS(name=n, description="", input_schema={})
            for n in (
                "entity_home_fast",
                "peek",
                "home_screen",
                "tap",
            )
        ]

    async def call_tool(self, name, arguments):
        self.calls.append(name)
        if name == "entity_home_fast":
            # The in-process MCPServer may encode a dict as one JSON text block.
            return NS(
                content=[NS(type="text", text=json.dumps(self.report))], is_error=False
            )
        assert name == "peek"
        return NS(
            content=[NS(type="image", mime_type="image/jpeg", data="frame")],
            is_error=False,
        )


def unexpected_provider():
    pytest.fail("This Home result must not invoke the model.")


@pytest.mark.parametrize("moved", [False, True])
def test_fast_home_finishes_without_model(moved):
    mcp = HomeMCP({"status": "done", "moved": moved})
    outcome, summary = asyncio.run(
        run_request("Volver a Inicio", mcp, unexpected_provider)
    )
    assert outcome == "done" and "Inicio" in summary
    assert mcp.calls == ["entity_home_fast"]


@pytest.mark.parametrize("unexpected_move", [False, True])
def test_uncertain_home_after_motion_can_only_verify(unexpected_move):
    mcp = HomeMCP({"status": "unknown", "moved": True})

    class Verifier:
        async def chat(self, history, tools):
            assert [t["name"] for t in tools] == ["finish_task"]
            assert history[-1].content[0].data_b64 == "frame"
            call = (
                ToolCall("x", "home_screen", {})
                if unexpected_move
                else ToolCall(
                    "x", "finish_task", {"outcome": "done", "summary": "Home."}
                )
            )
            return AssistantMessage("", [call], "tool_use")

        async def aclose(self):
            pass

    outcome, _ = asyncio.run(run_request("Go Home", mcp, Verifier))
    assert outcome == ("failed" if unexpected_move else "done")
    assert mcp.calls == ["entity_home_fast", "peek"]


@pytest.mark.parametrize("status", ["unknown", "unavailable"])
def test_home_observes_before_requesting_the_first_model_decision(status):
    mcp = HomeMCP({"status": status, "moved": False})

    class Navigator:
        async def chat(self, history, tools):
            assert {t["name"] for t in tools} == {
                "peek",
                "tap",
                "home_screen",
                "finish_task",
            }
            assert mcp.calls == ["entity_home_fast", "peek"]
            assert history[-2].tool_calls[0].name == "peek"
            assert history[-1].content[0].data_b64 == "frame"
            call = ToolCall("f", "finish_task", {"outcome": "done", "summary": "Home."})
            return AssistantMessage("", [call], "tool_use")

        async def aclose(self):
            pass

    assert asyncio.run(run_request("Go Home", mcp, Navigator)) == ("done", "Home.")
    assert mcp.calls == ["entity_home_fast", "peek"]


@pytest.mark.parametrize("no_frame", ["tool_error", "error_result", "text_only"])
def test_missing_home_fallback_view_cannot_move_or_invoke_model(no_frame):
    class NoView(HomeMCP):
        async def call_tool(self, name, arguments):
            if name != "peek":
                return await super().call_tool(name, arguments)
            self.calls.append(name)
            if no_frame == "tool_error":
                raise ToolError("camera unavailable")
            return NS(
                content=[NS(type="text", text="camera unavailable")],
                is_error=no_frame == "error_result",
            )

    mcp = NoView({"status": "unknown", "moved": False})
    outcome, _ = asyncio.run(run_request("Return to Home", mcp, unexpected_provider))
    assert outcome == "failed"
    assert mcp.calls == ["entity_home_fast", "peek"]


def test_bad_fast_home_reply_preserves_uncertainty():
    mcp = HomeMCP({"status": "done"})
    assert asyncio.run(run_request("Return to Home", mcp, unexpected_provider)) == (
        "failed",
        "@unconfirmed",
    )
    assert mcp.calls == ["entity_home_fast"]


@pytest.fixture
def home_jpeg():
    output = BytesIO()
    Image.new("RGB", (8, 16), "green").save(output, format="JPEG")
    return base64.b64encode(output.getvalue()).decode("ascii")


@pytest.mark.parametrize("moved", [False, True])
def test_direct_home_image_reaches_first_decision_without_peek(home_jpeg, moved):
    mcp = HomeMCP({"status": "unknown", "moved": moved, "view_jpeg": home_jpeg})

    class Decide:
        async def chat(self, history, tools):
            allowed = {t["name"] for t in tools}
            assert allowed == (
                {"finish_task"} if moved else {"peek", "home_screen", "finish_task"}
            )
            assert history[-2].tool_calls[0].name == "entity_home_fast"
            (image,) = history[-1].content
            assert image.media_type == "image/jpeg" and image.data_b64 == home_jpeg
            return AssistantMessage(
                "",
                [ToolCall("f", "finish_task", {"outcome": "done", "summary": "Home."})],
                "tool_use",
            )

        async def aclose(self):
            pass

    assert asyncio.run(run_request("Return to Home", mcp, Decide)) == ("done", "Home.")
    assert mcp.calls == ["entity_home_fast"]


@pytest.mark.parametrize("invalid", ["bad", "dGV4dA==", "/9j/AAAA/9k="])
def test_invalid_direct_jpeg_uses_camera_peek(invalid):
    mcp = HomeMCP({"status": "unknown", "moved": True, "view_jpeg": invalid})

    class Decide:
        async def chat(self, history, tools):
            assert history[-1].content[0].data_b64 == "frame"
            assert [t["name"] for t in tools] == ["finish_task"]
            return AssistantMessage(
                "",
                [
                    ToolCall(
                        "f", "finish_task", {"outcome": "failed", "summary": "Unknown."}
                    )
                ],
                "tool_use",
            )

        async def aclose(self):
            pass

    assert asyncio.run(run_request("Return to Home", mcp, Decide)) == (
        "failed",
        "Unknown.",
    )
    assert mcp.calls == ["entity_home_fast", "peek"]


@pytest.mark.parametrize("has_boxes", [False, True])
def test_direct_home_requires_fresh_boxes_before_exposing_tap(home_jpeg, has_boxes):
    class WithListing(HomeMCP):
        async def call_tool(self, name, args):
            result = await super().call_tool(name, args)
            if name == "peek" and has_boxes:
                result.content.append(
                    NS(
                        type="text",
                        text=LISTING_HEADER + '\n1 [icon] "" [0.1,0.1,0.2,0.2] 0.8',
                    )
                )
            return result

    mcp = WithListing({"status": "unknown", "moved": False, "view_jpeg": home_jpeg})

    class Decide:
        async def chat(self, history, tools):
            if mcp.calls == ["entity_home_fast"]:
                assert "tap" not in [t["name"] for t in tools]
                return AssistantMessage("", [ToolCall("p", "peek", {})], "tool_use")
            assert ("tap" in [t["name"] for t in tools]) == has_boxes
            return AssistantMessage(
                "",
                [ToolCall("f", "finish_task", {"outcome": "done", "summary": "Home."})],
                "tool_use",
            )

        async def aclose(self):
            pass

    assert asyncio.run(run_request("Go Home", mcp, Decide)) == ("done", "Home.")
    assert mcp.calls == ["entity_home_fast", "peek"]


@pytest.mark.parametrize("first_call", ["home_screen", "tap"])
def test_unannotated_app_allows_home_but_rejects_coordinate_tap(home_jpeg, first_call):
    class Phone(HomeMCP):
        async def call_tool(self, name, args):
            if name == "home_screen":
                self.calls.append(name)
                return NS(
                    is_error=False,
                    content=[NS(type="image", mime_type="image/jpeg", data="home")],
                )
            return await super().call_tool(name, args)

    mcp = Phone({"status": "unknown", "moved": False, "view_jpeg": home_jpeg})

    class Navigate:
        async def chat(self, history, tools):
            call = (
                ToolCall("go", first_call, {})
                if len(mcp.calls) == 1
                else ToolCall(
                    "f", "finish_task", {"outcome": "done", "summary": "Home."}
                )
            )
            return AssistantMessage("", [call], "tool_use")

        async def aclose(self):
            pass

    state, _ = asyncio.run(run_request("Go Home", mcp, Navigate))
    if first_call == "home_screen":
        assert state == "done" and mcp.calls == ["entity_home_fast", "home_screen"]
    else:
        assert state == "failed" and mcp.calls == ["entity_home_fast"]


@pytest.mark.parametrize("retry", ["home_screen", "tap"])
def test_home_model_recovery_cannot_move_again_even_after_fresh_peek(home_jpeg, retry):
    class Phone(HomeMCP):
        async def call_tool(self, name, args):
            if name == "home_screen":
                self.calls.append(name)
                return NS(
                    is_error=False, content=[NS(type="text", text="View unavailable.")]
                )
            result = await super().call_tool(name, args)
            if name == "peek":
                result.content.append(
                    NS(
                        type="text",
                        text=LISTING_HEADER + '\n1 [icon] "" [0.1,0.1,0.2,0.2] 0.8',
                    )
                )
            return result

    mcp = Phone({"status": "unknown", "moved": False, "view_jpeg": home_jpeg})

    class RepeatsGesture:
        async def chat(self, history, tools):
            names = {t["name"] for t in tools}
            if mcp.calls[-1] == "entity_home_fast":
                name = "home_screen"
                assert name in names
            else:
                assert names == {"finish_task", "peek"}
                name = "peek" if mcp.calls[-1] == "home_screen" else retry
            return AssistantMessage(
                "", [ToolCall("call" + str(len(mcp.calls)), name, {})], "tool_use"
            )

        async def aclose(self):
            pass

    assert asyncio.run(run_request("Volvé a Inicio y esperá", mcp, RepeatsGesture)) == (
        "failed",
        "@unconfirmed",
    )
    assert mcp.calls == ["entity_home_fast", "home_screen", "peek"]


class PhotosHomeMCP(HomeMCP):
    def __init__(self, photos, home=None, missing=""):
        super().__init__(home or {"status": "done", "moved": True})
        self.photos = photos
        self.missing = missing

    async def list_tools(self):
        normal = await super().list_tools()
        normal.append(
            NS(name="entity_open_photos_fast", description="", input_schema={})
        )
        return [t for t in normal if t.name != self.missing]

    async def call_tool(self, name, args):
        if name != "entity_open_photos_fast":
            return await super().call_tool(name, args)
        self.calls.append(name)
        if isinstance(self.photos, Exception):
            raise self.photos
        return NS(is_error=False, structured_content=self.photos, content=[])


@pytest.mark.parametrize(
    ("text", "summary"),
    [
        ("¡Abrí Fotos y volvé a Inicio!", "Fotos"),
        ("Open Photos and return to Home.", "Photos"),
    ],
)
def test_photos_home_chain_is_ordered_and_skips_model(text, summary, caplog):
    mcp = PhotosHomeMCP(
        {"status": "done", "moved": True, "confirmed_monotonic_ns": time.monotonic_ns()}
    )
    with caplog.at_level("INFO", logger="entity.entity.dispatcher"):
        outcome, message = asyncio.run(run_request(text, mcp, unexpected_provider))
    assert outcome == "done" and summary in message
    assert mcp.calls == ["entity_open_photos_fast", "entity_home_fast"]
    (transition,) = [
        r for r in caplog.records if getattr(r, "event", None) == "task.photos_to_home"
    ]
    assert "unavailable" not in transition.getMessage()


@pytest.mark.parametrize(
    "photos",
    [
        {"status": "unknown", "moved": True},
        {"status": "unknown", "moved": False},
        {"status": "unavailable", "moved": False},
        {"status": "done"},
        ToolError("reply lost"),
    ],
)
def test_unconfirmed_photos_ends_without_more_actions(photos):
    mcp = PhotosHomeMCP(photos)
    outcome, reason = asyncio.run(
        run_request("Abrí Fotos y volvé a Inicio", mcp, unexpected_provider)
    )
    assert outcome == "failed" and "Fotos" in reason
    assert mcp.calls == ["entity_open_photos_fast"]


@pytest.mark.parametrize(
    ("missing", "instruction"),
    [
        ("entity_home_fast", "Open Photos and return to Home"),
        ("entity_open_photos_fast", "Open Photos and return to Home"),
        ("", "Open Photos and return to Home then publish"),
    ],
)
def test_unavailable_or_different_chain_preserves_the_complete_general_request(
    missing, instruction
):
    mcp = PhotosHomeMCP({"status": "done", "moved": True}, missing=missing)

    class Agent:
        async def chat(self, history, tools):
            assert history[1].content == instruction
            assert not mcp.calls
            assert all(not t["name"].startswith("entity_") for t in tools)
            return AssistantMessage(
                "",
                [
                    ToolCall(
                        "x",
                        "finish_task",
                        {"outcome": "failed", "summary": "No current view."},
                    )
                ],
                "tool_use",
            )

        async def aclose(self):
            pass

    assert asyncio.run(run_request(instruction, mcp, Agent)) == (
        "failed",
        "No current view.",
    )
    assert mcp.calls == []


def test_photos_is_not_reopened_when_return_to_home_needs_verification(home_jpeg):
    mcp = PhotosHomeMCP(
        {"status": "done", "moved": True},
        {"status": "unknown", "moved": True, "view_jpeg": home_jpeg},
    )

    class Verifier:
        async def chat(self, history, tools):
            assert history[1].content == "Return to Home"
            assert [t["name"] for t in tools] == ["finish_task"]
            return AssistantMessage(
                "", [ToolCall("repeat", "entity_open_photos_fast", {})], "tool_use"
            )

        async def aclose(self):
            pass

    outcome, reason = asyncio.run(
        run_request("Open Photos and return to Home", mcp, Verifier)
    )
    assert outcome == "failed" and "Photos" in reason
    assert mcp.calls == ["entity_open_photos_fast", "entity_home_fast"]


def test_lost_home_reply_preserves_verified_photos_and_stops():
    class LostReply(PhotosHomeMCP):
        async def call_tool(self, name, args):
            if name == "entity_home_fast":
                self.calls.append(name)
                raise ToolError("Home result unavailable")
            return await super().call_tool(name, args)

    mcp = LostReply({"status": "done", "moved": True})
    outcome, reason = asyncio.run(
        run_request("Open Photos and return to Home", mcp, unexpected_provider)
    )
    assert outcome == "failed" and "verified Photos" in reason
    assert mcp.calls == ["entity_open_photos_fast", "entity_home_fast"]


@pytest.mark.parametrize(
    "page,moved,expected",
    [
        ("home", False, "done"),
        ("home", True, "done"),
        ("dialog", False, "failed"),
        ("dialog", True, "failed"),
        ("app", True, "failed"),
    ],
)
def test_luna_home_result_never_repeats_a_gesture(
    home_jpeg, monkeypatch, page, moved, expected
):
    async def classify(frame):
        assert frame.data == base64.b64decode(home_jpeg)
        assert (frame.width, frame.height) == (8, 16)
        return page

    monkeypatch.setattr(dispatcher, "classify_home_frame", classify)
    mcp = HomeMCP({"status": "unknown", "moved": moved, "view_jpeg": home_jpeg})
    outcome, _ = asyncio.run(run_request("Volver a Inicio", mcp, unexpected_provider))
    assert outcome == expected
    assert mcp.calls == ["entity_home_fast"]


def test_operator_rejects_other_chat_providers(monkeypatch):
    monkeypatch.setattr(
        dispatcher, "resolve", lambda: ("anthropic/other-model", "test")
    )
    monkeypatch.setattr(dispatcher, "make_chat_provider", unexpected_provider)
    with pytest.raises(ProviderConfigurationError, match="OpenAI"):
        dispatcher.configured_provider()


def test_failed_decisions_request_reuses_frame_for_chat(
    home_jpeg, monkeypatch, respx_mock
):
    monkeypatch.setattr(config.CONFIG.decision, "verify_home", True)
    monkeypatch.setenv("OPENAI_API_KEY", "test-fixture")
    route = respx_mock.post("https://api.openai.com/v1/decisions").respond(403)
    mcp = HomeMCP({"status": "unknown", "moved": True, "view_jpeg": home_jpeg})

    class Chat:
        async def chat(self, history, tools):
            assert [tool["name"] for tool in tools] == ["finish_task"]
            assert history[-1].content[0].data_b64 == home_jpeg
            return AssistantMessage(
                "",
                [ToolCall("f", "finish_task", {"outcome": "done", "summary": "Home."})],
                "tool_use",
            )

        async def aclose(self):
            pass

    assert asyncio.run(run_request("Return to Home", mcp, Chat)) == ("done", "Home.")
    assert mcp.calls == ["entity_home_fast"]
    assert route.call_count == 1
