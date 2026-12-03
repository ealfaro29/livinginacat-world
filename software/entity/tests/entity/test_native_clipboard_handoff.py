import json

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from entity.common import paths
from entity.core.bridge.handler import handle_clipboard_fetch
from entity.core.server.app import build_server


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "HOME", tmp_path)
    monkeypatch.setenv("ENTITY_ON_DEMAND", "1")
    return build_server()


async def prepare(server, text):
    result = await server.mcp.call_tool(
        "entity_prepare_shortcut_clipboard", {"text": text}
    )
    return (result.structured_content or json.loads(result.content[0].text))["ticket"]


async def status(server, ticket):
    result = await server.mcp.call_tool(
        "entity_shortcut_clipboard_receipt", {"ticket": ticket}
    )
    return (result.structured_content or json.loads(result.content[0].text))["status"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("instruction", "term"),
    [
        ("Abrí @chatgptricks en Instagram", "chatgptricks"),
        ("Buscá en X «rock y después pop»", "rock y después pop"),
        ("Search YouTube for café", "café"),
        (
            "Buscá en Instagram canciones «ahora y después»",
            "canciones «ahora y después»",
        ),
    ],
)
async def test_installed_get_returns_exact_active_term_and_acks_only_its_own_fetch(
    server, instruction, term
):
    tasks = server.entity
    job = tasks.submit(instruction, "shortcut-test")
    assert tasks.claim_due()["id"] == job
    bridge = server.bridge
    bridge.send_text("old")
    with tasks.executing_web(job):
        ticket = await prepare(server, term)
        assert await prepare(server, term) == ticket
        assert await status(server, "other-ticket") == "expired"
        assert await status(server, ticket) == "pending"
        assert bridge.clipboard_state()["text"] is None
        assert not bridge.mark_clipboard_copied(bridge.clipboard_state()["text_id"])
        assert await status(server, ticket) == "pending"
        fetched = await handle_clipboard_fetch(None, bridge)
        assert fetched.body == term.encode()
        assert fetched.headers["Cache-Control"] == "no-store"
        assert fetched.headers["content-type"].startswith("text/plain")
        assert not bridge.is_copied()
        # A retried HTTP GET can retrieve the same value until its receipt is consumed.
        assert bridge.fetch_text() == term
        assert await status(server, ticket) == "fetched"
        assert await status(server, ticket) == "fetched"
        assert (await handle_clipboard_fetch(None, bridge)).status_code == 204
        retry = await prepare(server, term)
        assert retry != ticket
        assert await status(server, retry) == "pending"


@pytest.mark.asyncio
async def test_pause_stop_replacement_and_legacy_clipboard_are_isolated(server):
    tasks = server.entity
    tid = tasks.enqueue("Abrí @old en Instagram", "manual-old")["id"]
    await tasks.start(tid)
    # Manual titles are available only to the task-bound shortcut, never added to public state.
    assert tasks.phone_action() is None
    with pytest.raises(ToolError, match="match"):
        await prepare(server, "wrong")
    old = await prepare(server, "old")
    tasks.control(tid, "pause")
    assert server.bridge.fetch_text() is None
    tasks.control(tid, "resume")
    assert server.bridge.fetch_text() == "old"
    await tasks.finish(tid, "failed")
    assert server.bridge.fetch_text() is None
    tid = tasks.enqueue("Open @new on Instagram", "manual-new")["id"]
    await tasks.start(tid)
    new = await prepare(server, "new")
    assert new != old
    assert await status(server, old) == "expired"
    assert await status(server, new) == "pending"
    server.bridge.send_text("other operation")
    assert server.bridge.fetch_text() == "other operation"
    assert await status(server, new) == "expired"


@pytest.mark.asyncio
async def test_existing_clipboard_request_cannot_restage_any_text_or_use_a_wrong_worker(
    server,
):
    tasks = server.entity
    job = tasks.submit("Buscá lo que copié en Instagram", "clipboard-search")
    tasks.claim_due()
    with pytest.raises(ToolError, match="running task"):
        await prepare(server, "unrelated")
    with tasks.executing_web(job), pytest.raises(ToolError, match="match"):
        await prepare(server, "unrelated")
    assert server.bridge.fetch_text() is None


@pytest.mark.asyncio
async def test_timed_out_ticket_rejects_late_get_and_stop_revokes_replacement(
    server, monkeypatch
):
    from types import SimpleNamespace

    from entity.core.bridge import state

    clock = SimpleNamespace(now=500.0)
    monkeypatch.setattr(state, "time", SimpleNamespace(monotonic=lambda: clock.now))
    tasks = server.entity
    tid = tasks.enqueue("Abrí @ejemplo en Instagram", "manual-expire")["id"]
    await tasks.start(tid)
    ticket = await prepare(server, "ejemplo")
    clock.now += 301
    assert server.bridge.fetch_text() is None
    assert await status(server, ticket) == "expired"
    new = await prepare(server, "ejemplo")
    assert new != ticket
    assert await status(server, new) == "pending"
    tasks.control(tid, "stop")
    assert server.bridge.fetch_text() is None
