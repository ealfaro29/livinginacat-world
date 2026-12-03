"""Setup completion routes retain the asynchronous readiness contract."""

import json
from unittest.mock import MagicMock

import pytest

from entity.core.setup import completion_routes
from tests.core.conftest import stream_request


def test_completion_register_wires_all_routes(fake_mcp):
    completion_routes.register(fake_mcp, MagicMock())

    paths = {(p, ms[0]) for p, ms, _ in fake_mcp.routes}

    assert paths == {("/api/phone/home", "POST"), ("/api/ready", "POST")}


# ---------- /api/phone/home ----------


@pytest.mark.asyncio
async def test_home_screen_route_dispatches(fake_mcp) -> None:
    pl = MagicMock()
    completion_routes.register(fake_mcp, pl)

    resp = await fake_mcp.get("/api/phone/home", "POST")(stream_request(b""))

    pl.home_screen.assert_called_once()
    pl.become_ready.assert_not_called()
    assert json.loads(bytes(resp.body).decode()) == {"ok": True}


@pytest.mark.asyncio
async def test_home_screen_route_returns_503_on_failure(
    fake_mcp,
) -> None:
    pl = MagicMock()
    pl.home_screen.side_effect = RuntimeError("arm jammed")
    completion_routes.register(fake_mcp, pl)

    resp = await fake_mcp.get("/api/phone/home", "POST")(stream_request(b""))

    assert resp.status_code == 503


# ---------- /api/ready ----------


@pytest.mark.asyncio
async def test_ready_route_returns_ok_immediately(
    fake_mcp,
    async_request,
) -> None:
    pl = MagicMock()
    completion_routes.register(fake_mcp, pl)

    resp = await fake_mcp.get("/api/ready", "POST")(async_request())

    assert json.loads(bytes(resp.body).decode()) == {"ok": True}


@pytest.mark.asyncio
async def test_ready_route_fires_become_ready_off_thread(
    fake_mcp, async_request
) -> None:
    # Fire-and-forget on the default executor: the response must not wait
    # for the settle, but become_ready (settle THEN mark) must run.
    import asyncio
    import threading

    from tests.timing_helpers import WAIT_TIMEOUT, wait_for

    pl = MagicMock()
    loop = asyncio.get_running_loop()
    started = asyncio.Event()
    resume = threading.Event()
    finished = asyncio.Event()
    main_thread = threading.get_ident()
    errors = []

    def become_ready():
        try:
            assert threading.get_ident() != main_thread
            loop.call_soon_threadsafe(started.set)
            assert resume.wait(WAIT_TIMEOUT)
        except BaseException as exc:
            errors.append(exc)
        finally:
            loop.call_soon_threadsafe(finished.set)

    pl.become_ready.side_effect = become_ready
    completion_routes.register(fake_mcp, pl)

    try:
        await wait_for(fake_mcp.get("/api/ready", "POST")(async_request()))
        await wait_for(started.wait())
        assert not finished.is_set()
    finally:
        resume.set()
        await wait_for(finished.wait())
    assert errors == []
    pl.become_ready.assert_called_once()


def _finish_request(key="a" * 32):
    return stream_request(
        json.dumps({"finish_setup": True, "request_id": key}).encode()
    )


@pytest.mark.asyncio
async def test_cancelled_request_still_finishes_without_another_client(
    fake_mcp, monkeypatch
):
    import asyncio
    import threading

    from tests.timing_helpers import WAIT_TIMEOUT, wait_for

    controller = MagicMock()
    controller.rig.ready = False
    loop = asyncio.get_running_loop()
    started = asyncio.Event()
    finished = asyncio.Event()
    release = threading.Event()

    def home():
        loop.call_soon_threadsafe(started.set)
        assert release.wait(WAIT_TIMEOUT)

    def ready():
        controller.rig.ready = True
        loop.call_soon_threadsafe(finished.set)
        return True

    controller.home_screen.side_effect = home
    controller.become_ready.side_effect = ready
    monkeypatch.setattr(completion_routes, "HOME_SETTLE_SECONDS", 0)
    completion_routes.register(fake_mcp, controller)
    endpoint = fake_mcp.get("/api/phone/home", "POST")
    request = asyncio.create_task(endpoint(_finish_request()))
    try:
        await wait_for(started.wait())
        request.cancel()
        with pytest.raises(asyncio.CancelledError):
            await request
    finally:
        release.set()
    await wait_for(finished.wait())
    response = await endpoint(_finish_request())
    assert response.status_code == 200
    assert json.loads(response.body) == {"ok": True, "finish_setup": True}
    controller.home_screen.assert_called_once()
    controller.become_ready.assert_called_once()


@pytest.mark.asyncio
async def test_joined_clients_retry_only_readiness_after_home_succeeded(
    fake_mcp, monkeypatch
):
    import asyncio
    import threading

    from tests.timing_helpers import WAIT_TIMEOUT, wait_for

    controller = MagicMock()
    controller.rig.ready = False

    def ready_after_retry():
        controller.rig.ready = controller.become_ready.call_count == 2
        return controller.rig.ready

    controller.become_ready.side_effect = ready_after_retry
    started = asyncio.Event()
    release = threading.Event()
    loop = asyncio.get_running_loop()

    def home():
        loop.call_soon_threadsafe(started.set)
        assert release.wait(WAIT_TIMEOUT)

    controller.home_screen.side_effect = home
    monkeypatch.setattr(completion_routes, "HOME_SETTLE_SECONDS", 0)
    completion_routes.register(fake_mcp, controller)
    endpoint = fake_mcp.get("/api/phone/home", "POST")
    first = asyncio.create_task(endpoint(_finish_request()))
    try:
        await wait_for(started.wait())
        joined = asyncio.create_task(endpoint(_finish_request("b" * 32)))
        await asyncio.sleep(0)
    finally:
        release.set()
    for response in await asyncio.gather(first, joined):
        assert json.loads(response.body)["phase"] == "ready"
    assert (await endpoint(_finish_request("b" * 32))).status_code == 200
    controller.home_screen.assert_called_once()
    assert controller.become_ready.call_count == 2


@pytest.mark.asyncio
async def test_failed_home_never_triggers_readiness(fake_mcp, monkeypatch):
    controller = MagicMock()
    controller.rig.ready = False
    controller.home_screen.side_effect = [RuntimeError("arm unavailable"), None]

    def set_ready():
        controller.rig.ready = True
        return True

    controller.become_ready.side_effect = set_ready
    monkeypatch.setattr(completion_routes, "HOME_SETTLE_SECONDS", 0)
    completion_routes.register(fake_mcp, controller)
    endpoint = fake_mcp.get("/api/phone/home", "POST")
    response = await endpoint(_finish_request())
    assert response.status_code == 503
    assert json.loads(response.body)["phase"] == "home"
    controller.become_ready.assert_not_called()
    assert (await endpoint(_finish_request())).status_code == 200
    assert controller.home_screen.call_count == 2
    controller.become_ready.assert_called_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "raw",
    [
        b"null",
        b"{",
        b'{"finish_setup":false}',
        b'{"finish_setup":true,"request_id":"bad"}',
    ],
)
async def test_invalid_intent_neither_moves_nor_marks_ready(fake_mcp, raw):
    controller = MagicMock()
    completion_routes.register(fake_mcp, controller)
    endpoint = fake_mcp.get("/api/phone/home", "POST")
    assert (await endpoint(stream_request(raw))).status_code == 400
    controller.home_screen.assert_not_called()
    controller.become_ready.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("hardware", "origin", "precision", "reason"),
    [
        (False, True, True, "hardware_not_ready"),
        (True, False, True, "reference_unconfirmed"),
        (True, True, False, "precision_unverified"),
    ],
)
async def test_stale_ready_cannot_move_home_or_complete_with_missing_prerequisites(
    fake_mcp, hardware, origin, precision, reason
):
    controller = MagicMock()
    rig = controller.rig
    rig.ready = True
    rig.hardware_ready = hardware
    rig.origin_pinned = origin
    rig.calibration.precision_verified = precision
    completion_routes.register(fake_mcp, controller)
    response = await fake_mcp.get("/api/phone/home", "POST")(_finish_request())
    assert response.status_code == 409
    assert json.loads(response.body) == {
        "finish_setup": True,
        "phase": "prerequisites",
        "error": reason,
    }
    controller.home_screen.assert_not_called()
    controller.become_ready.assert_not_called()


@pytest.mark.asyncio
async def test_lost_precision_during_settle_is_not_reported_ready(
    fake_mcp, monkeypatch
):
    controller = MagicMock()
    rig = controller.rig
    rig.ready = False
    rig.origin_pinned = rig.hardware_ready = rig.calibration.precision_verified = True

    def invalidate():
        rig.ready = True
        rig.calibration.precision_verified = False
        return True

    controller.become_ready.side_effect = invalidate
    monkeypatch.setattr(completion_routes, "HOME_SETTLE_SECONDS", 0)
    completion_routes.register(fake_mcp, controller)
    response = await fake_mcp.get("/api/phone/home", "POST")(_finish_request())
    assert response.status_code == 503
    assert json.loads(response.body)["phase"] == "ready"
    controller.home_screen.assert_called_once()
