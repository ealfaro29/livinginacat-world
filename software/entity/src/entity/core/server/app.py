"""Application assembly: construct singletons and wire registrations.

``build_server()`` is the one assembly function: it constructs a fresh
set of state objects (orchestrator, bridge, calibration page, phone
page, MCP instance, phone-plane app) and binds every tool/route module
to them. The module-level ``default_bundle = build_server(...)`` keeps the
historical import-time singletons — `entity.core.server.__init__`
re-exports the public surface — while tests can call ``build_server()``
for an isolated wiring.
"""

import dataclasses
import logging
import os
from typing import TYPE_CHECKING

from starlette.applications import Starlette

from entity.common import paths
from entity.core import Entity
from entity.core.bridge import BridgeState, CalibrationState, PageState
from entity.core.server.assets import register as _register_assets
from entity.core.server.bridge import register as _register_bridge
from entity.core.server.bridge import register_phone as _register_bridge_phone
from entity.core.server.mcp import build_mcp, mcp
from entity.core.server.planes import (
    ControlGate,
    PhoneApp,
    build_bridge_app,
    build_control_app,
)
from entity.core.server.status import register as _register_status
from entity.core.server.tools import register as _register_tools
from entity.core.server.watch import register as _register_watch
from entity.core.setup.calibration_routes import register as _register_calibration
from entity.core.setup.completion_routes import register as _register_completion
from entity.core.setup.hardware_routes import register as _register_hardware
from entity.core.setup.run_log import SetupRecorder
from entity.entity.panel import MKSPublisher
from entity.entity.routes import register as register_entity
from entity.entity.tasks import Tasks

if TYPE_CHECKING:
    from mcp.server.mcpserver import MCPServer

log = logging.getLogger(__name__)


@dataclasses.dataclass(frozen=True)
class ServerBundle:
    """One fully-wired server: state objects + the two route collectors."""

    controller: Entity
    bridge: BridgeState
    calib: CalibrationState
    phone: PageState
    mcp: "MCPServer"
    phone_app: PhoneApp
    entity: Tasks | None = None
    panel: MKSPublisher | None = None


def build_server(mcp_instance: "MCPServer | None" = None) -> ServerBundle:
    """Construct and wire a complete server assembly.

    Each call returns a fresh, isolated wiring (state objects + tool and
    route registrations), so tests can assemble a server without
    touching the module-level default. ``mcp_instance`` lets the default
    assembly reuse the ``core.server.mcp`` singleton; omitted, a fresh
    MCPServer is built (registering twice on one instance would collide).

    Calibration starts empty. The on-disk bundle at
    `~/.local/share/entity/active-profile/calibration/bundle.json` is loaded ONLY by
    `--warm-start` (in `core/server/warm_start.py:try_resume`). A plain
    `entity server` boot ignores the bundle so a stale calibration
    can't silently leak into a fresh setup. `cli/status.py` and
    `cli/doctor.py` still read the bundle directly from disk for
    display purposes.
    """
    mcp_ = mcp_instance if mcp_instance is not None else build_mcp()
    pl = Entity()
    bridge = BridgeState()
    calib = CalibrationState()
    phone = PageState(bridge, calib)
    pl.rig.attach_bridge(bridge)
    pl.rig.setup_recording = SetupRecorder(
        lambda: {
            "hardware": pl.rig.status(),
            "calibration": pl.rig.calibration.to_dict(),
            "assistive_touch_position": pl.rig.assistive_touch.at_screen,
            "assistive_touch_radius": pl.rig.assistive_touch.at_radius_screen,
            "phone": {
                "bridge_connected": bridge.connected,
                "requested_mode": phone.mode,
                "calibration_page": calib.get_state(),
            },
        }
    )

    # Control plane on `mcp_` (loopback), phone-facing routes on
    # `phone_app` (LAN) — see core/server/planes.py for the split and
    # its gates.
    phone_app = PhoneApp()
    _register_assets(mcp_)
    entity = (
        Tasks(paths.HOME / "entity" / "tasks.sqlite3")
        if os.environ.get("ENTITY_ON_DEMAND") == "1"
        else None
    )
    if (
        os.environ.get("ENTITY_STARTUP_REFERENCE") == "1"
        and os.environ.get("ENTITY_RESUME_CLEAN") == "1"
    ):
        from entity.entity.reference_control import StartupReference

        pl.rig.reference_check = StartupReference(
            pl, calib, phone, paths.calibration_dir(), entity
        )
    _register_tools(mcp_, pl, entity)
    panel = (
        MKSPublisher(entity, pl.rig)
        if entity is not None and os.environ.get("ENTITY_MKS_PANEL") == "1"
        else None
    )
    if entity is not None:
        register_entity(mcp_, entity, pl.rig, panel)
    _register_status(mcp_, pl.rig)
    _register_bridge(mcp_, bridge, phone)
    _register_bridge_phone(phone_app, bridge, calib, phone)
    _register_hardware(mcp_, pl.rig, phone)
    _register_calibration(mcp_, pl.rig, bridge, calib, phone)
    _register_completion(mcp_, pl)
    _register_watch(mcp_, pl)
    return ServerBundle(
        controller=pl,
        bridge=bridge,
        calib=calib,
        phone=phone,
        mcp=mcp_,
        phone_app=phone_app,
        entity=entity,
        panel=panel,
    )


# ─── Default assembly (import-time singletons) ──────────────
# `default_bundle` is the public handle — external consumers (the CLI's
# warm-start thread) read the assembly through it instead of reaching
# for this module's underscore aliases.

default_bundle = build_server(mcp_instance=mcp)
controller = default_bundle.controller
_bridge = default_bundle.bridge
_calib = default_bundle.calib
_phone = default_bundle.phone
_phone_app = default_bundle.phone_app


def shutdown() -> None:
    """Clean up hardware resources."""
    try:
        if default_bundle.panel is not None:
            default_bundle.panel.stop()
        controller.shutdown()
    finally:
        if controller.rig.setup_recording is not None:
            controller.rig.setup_recording.close()


def build_apps(host: str = "127.0.0.1") -> tuple[ControlGate, Starlette]:
    """(control_asgi, bridge_asgi) — built on demand by `cli/server.py`.
    `streamable_http_app()` is lazy-init inside MCPServer, so this is safe
    to call once serving is about to start. `host` is the control bind."""
    if os.environ.get("ENTITY_RESUME_CLEAN") == "1":
        controller.rig.begin_managed_restart()
    if default_bundle.entity is not None:
        default_bundle.entity.recover()
    if default_bundle.panel is not None:
        default_bundle.panel.start()
    background = None
    if default_bundle.entity is not None:
        from functools import partial

        from entity.entity.dispatcher import serve_queue

        background = partial(serve_queue, default_bundle.entity, controller.rig, mcp)
    return build_control_app(mcp, host, background), build_bridge_app(_phone_app)
