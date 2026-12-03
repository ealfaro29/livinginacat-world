"""Top-level pytest fixtures and import-time isolation.

Two non-obvious pieces:

1. **`ENTITY_HOME` is read once at `entity.common.paths` import time** (line:
   `HOME = Path(os.environ.get("ENTITY_HOME", "~/.local/share/entity/active-profile")).expanduser()`).
   We set it at module load, before any test or fixture runs, so the first
   `import entity` resolves `paths.HOME` to a session-scoped tmp dir
   instead of the real `~/.local/share/entity/active-profile`.

2. **Per-test isolation** — the autouse `entity_home` fixture re-points
   `paths.HOME` and `paths.LOG_DIR` to a per-test tmp dir, so tests that
   write under HOME don't bleed state across each other.
"""

from __future__ import annotations

import hashlib
import logging
import os
import tempfile
from pathlib import Path

import pytest
from hypothesis import settings

# These are correctness tests, not benchmarks. Inherit the active profile's
# example count, database and health checks; only remove the implicit
# per-example wall-clock assertion, including for tests without @settings.
settings.register_profile("entity", parent=settings(), deadline=None)
settings.load_profile("entity")


def pytest_make_parametrize_id(config, val, argname):
    """Keep large payloads out of Windows' bounded per-variable environment."""
    if isinstance(val, str) and len(val) > 256:
        digest = hashlib.sha256(
            val.encode("utf-8", errors="surrogatepass")
        ).hexdigest()[:12]
        return f"{argname}-{len(val)}chars-{digest}"
    return None


@pytest.fixture(scope="module")
def mcp_schemas():
    """Real registered schemas; no hardware or server connection."""
    import asyncio
    from unittest.mock import MagicMock

    from mcp.server.mcpserver import MCPServer

    from entity.core.server.tools import register

    server = MCPServer("test")
    register(server, MagicMock())
    return [
        {
            "name": tool.name,
            "description": tool.description or "",
            "input_schema": tool.input_schema,
        }
        for tool in asyncio.run(server.list_tools())
    ]


@pytest.fixture
def observation_blocks(monkeypatch):
    """Fresh, runtime-shaped image/listing pairs with real encoded pixels."""
    import base64

    import cv2
    import numpy as np

    from entity.common import config
    from entity.common.listing import Element, format_elements
    from entity.contract.observation import OBSERVATION_META, view_metadata

    # These fixtures exercise the offline navigation path with black stand-in
    # pixels. The Decisions integration has separate photo/transport tests.
    monkeypatch.setattr(config.CONFIG.decision, "verify_instagram_profile", False)
    ok, encoded = cv2.imencode(".jpg", np.zeros((120, 80, 3), dtype=np.uint8))
    assert ok
    jpeg = encoded.tobytes()

    def make(*, source="camera", listing=None):
        if listing is None:
            listing = format_elements(
                [
                    Element(0, "icon", "", (0.1, 0.2, 0.3, 0.4), 0.87),
                    Element(1, "text", "搜索", (0.4, 0.2, 0.8, 0.4), 0.93),
                ]
            )
        return [
            {
                "type": "image",
                "mime_type": "image/jpeg",
                "data": base64.b64encode(jpeg).decode(),
                "_meta": {
                    OBSERVATION_META: view_metadata(jpeg, listing, source=source)
                },
            },
            {"type": "text", "text": listing},
        ]

    return make


# ---- module-load isolation (must run before any `import entity`) ----

_SESSION_HOME = Path(tempfile.mkdtemp(prefix="entity-test-session-"))
os.environ["ENTITY_HOME"] = str(_SESSION_HOME)


# ---- per-test fixtures ----


@pytest.fixture(autouse=True)
def _restore_logging():
    """Process-entry tests must not leave sinks or a DEBUG root in later tests."""
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    try:
        yield
    finally:
        for handler in root.handlers:
            if handler not in handlers and getattr(
                handler, "_entity_managed", False
            ):
                handler.close()
        root.handlers = handlers
        root.setLevel(level)


@pytest.fixture(autouse=True)
def _no_real_uvc(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep unit tests off the physical camera and host-independent.

    On macOS the darwin exposure setters reach the real camera over USB
    (IOKit control requests), and `camera_size_cap` depends on what the
    probe finds on the host. Pin the probe to "unavailable" and the cap
    to None so camera tests behave identically on every machine. The
    combination is deliberately unrealistic (on a real darwin rig
    "not tunable" implies the 1080p cap): "unavailable" is the hardware
    guard, "no cap" is the resolution default that keeps CONFIG-sized
    tests platform-independent. Disable the focus-range probe as well so
    Linux tests never query a connected V4L2 device. Tests of these probes
    patch their own state on top."""
    import sys

    if sys.platform == "darwin":
        from entity.port.backends import darwin

        monkeypatch.setattr(darwin, "_uvc_terminal", False)
    from entity import port as _platform

    monkeypatch.setattr(_platform, "camera_size_cap", lambda: None)
    monkeypatch.setattr(_platform, "camera_reset_controls", lambda: None)
    monkeypatch.setattr(_platform, "camera_focus_search_range", lambda index: None)


@pytest.fixture(autouse=True)
def entity_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Per-test isolated `~/.local/share/entity/active-profile`. Re-points `paths.HOME` / `paths.LOG_DIR`.

    Yields the path so tests that need to inspect on-disk state can.
    """
    home = tmp_path / "entity_home"
    home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("ENTITY_HOME", str(home))

    # `paths` was imported once at session start with the session tmp dir;
    # patch the live module attributes so callers in this test see the
    # per-test path.
    from entity.common import paths as _paths

    monkeypatch.setattr(_paths, "HOME", home)
    monkeypatch.setattr(_paths, "LOG_DIR", home / "log")
    return home


@pytest.fixture(autouse=True)
def scrub_proxy_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Strip proxy env vars so the suite is hermetic on proxied shells.

    A VPN client's `all_proxy=socks://…` leaking in from the developer's
    shell once produced 97 bogus failures: every test constructing a
    `trust_env=True` httpx client (providers, mcp_tool, poll) died in
    the constructor on the unsupported scheme. Tests that exercise proxy
    behavior set the vars they need via monkeypatch, which runs after
    this scrub.
    """
    for key in list(os.environ):
        if key.lower() in ("all_proxy", "http_proxy", "https_proxy", "no_proxy"):
            monkeypatch.delenv(key)


@pytest.fixture
def silenced_log() -> None:
    """Suppress all `entity.*` logger output for the duration of a test.

    Use when a unit test deliberately exercises an error path that emits
    `log.warning` / `log.error` and the noise drowns the test report.
    Don't apply blindly — silence by exception, not by default.
    """
    entity_logger = logging.getLogger("entity")
    prior_level = entity_logger.level
    entity_logger.setLevel(logging.CRITICAL + 1)
    try:
        yield
    finally:
        entity_logger.setLevel(prior_level)


@pytest.fixture
def decision_clock(monkeypatch):
    import time

    from freezegun import freeze_time

    from entity.decision import plugin
    from tests.timing_helpers import ManualTimeouts

    with freeze_time("2026-08-30 12:00", real_asyncio=True):
        # Proposals cross into engine code that uses monotonic(), so both
        # application clocks must share an epoch while the loop stays real.
        timeouts = ManualTimeouts(now=time.monotonic())
        monkeypatch.setattr(plugin, "asyncio", timeouts)
        yield timeouts
