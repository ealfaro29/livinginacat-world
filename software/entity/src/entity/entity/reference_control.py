"""One startup reference check per hardware session, with a durable crash interlock."""

import asyncio
import json
import logging
import re
import sqlite3
import threading
import uuid
from contextlib import closing

from starlette.responses import JSONResponse

from entity.core.calibration import park_receipt
from entity.core.calibration.parking import validate_taught_travel
from entity.port.processes import linux_boot_id

log = logging.getLogger(__name__)


class StartupReference:
    def __init__(self, controller, calib, phone, directory, tasks=None):
        self.controller = controller
        self.rig = controller.rig
        self.calib = calib
        self.phone = phone
        self.tasks = tasks
        self.path = directory / "startup-reference.sqlite3"
        self.boot = linux_boot_id()
        self.owner = uuid.uuid4().hex
        self.attempt = uuid.uuid4().hex
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.state = "starting"
        self.details = {}
        self.seed = None
        self.hardware = None

    def status(self):
        with self.lock:
            return {
                "state": self.state,
                "attempt": self.attempt,
                "seed": self.seed,
                **self.details,
            }

    def _open(self):
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path.touch(mode=0o600, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=2)
        db.execute("PRAGMA synchronous=EXTRA")
        return db

    def prepare(self):
        """Called after a successful managed reconnect, still under the hardware lock."""
        rig = self.rig
        rig.assert_locked()
        with self.lock:
            if self.state != "starting":
                return False
            arm, cal = rig.arm, rig.calibration
            try:
                if not (
                    arm
                    and cal.complete
                    and cal.precision_verified
                    and cal.travel_limits
                ):
                    raise ValueError("reference_geometry")
                validate_taught_travel(cal.pct_to_grbl, cal.travel_limits)
                signature = park_receipt.signature(cal, arm.port)
            except (TypeError, ValueError, ArithmeticError):
                self.state, self.details = (
                    "unavailable",
                    {"error": "reference_geometry"},
                )
                return False
            self.hardware = (arm, rig.cam, cal)
            with closing(self._open()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("""CREATE TABLE IF NOT EXISTS reference (
                    id INTEGER PRIMARY KEY CHECK(id=1), owner TEXT, boot TEXT,
                    profile TEXT, result TEXT, measurements TEXT)""")
                previous = db.execute(
                    "SELECT boot, profile, result FROM reference WHERE id=1"
                ).fetchone()
                trusted = previous is not None and previous[1:] == (signature, "ready")
                # A failed check revokes the pin. A subsequent manual calibration
                # can earn a new pin and a clean shutdown receipt for its own profile.
                # Use that measured park only on the same OS boot and only as the
                # starting position for the two-target check.
                recalibrated = (
                    previous is not None
                    and previous[2] == "failed"
                    and bool(self.boot)
                    and previous[0] == self.boot
                    and isinstance(previous[1], str)
                    and re.fullmatch(r"[0-9a-f]{64}", previous[1]) is not None
                    and previous[1] != signature
                    and rig._managed_restart
                )
                if (
                    (trusted or recalibrated)
                    and self.boot
                    and previous[0]
                    and rig.has_park_reference()
                ):
                    if self.boot != previous[0]:
                        # After a real power cycle the operator places the carriage at the stop.
                        self.seed = "rear_left"
                    else:
                        # A service-only restart leaves it at the software reference park.
                        self.seed = "park"
                # Recording this boot prevents an unclean systemd crash from looking
                # like a new power cycle if it happens while waiting for the phone.
                db.execute(
                    """INSERT INTO reference VALUES (1, ?, ?, ?, ?, NULL)
                    ON CONFLICT(id) DO UPDATE SET owner=excluded.owner, boot=excluded.boot,
                    profile=excluded.profile, result=excluded.result""",
                    (
                        self.owner,
                        self.boot,
                        signature,
                        "ready" if trusted else "unconfirmed",
                    ),
                )
            self.state = "waiting_bridge" if self.seed else "needs_reference"
        threading.Thread(
            target=self._watch, name="entity-startup-reference", daemon=True
        ).start()
        return True

    def startup_failed(self):
        with self.lock:
            if self.state == "starting":
                self.state, self.details = (
                    "unavailable",
                    {"error": "hardware_unavailable"},
                )

    def _record(self, result, details=None):
        with closing(self._open()) as db, db:
            write = db.execute(
                "UPDATE reference SET result=?, measurements=? WHERE id=1 AND owner=?",
                (result, json.dumps(details, allow_nan=False), self.owner),
            )
            if write.rowcount != 1:
                raise RuntimeError("reference_cancelled")

    def confirm(self, body):
        if (
            not isinstance(body, dict)
            or body.get("action") != "verify"
            or body.get("at_rear_left") is not True
        ):
            raise ValueError("invalid_action")
        with self.lock:
            if body.get("attempt") != self.attempt:
                raise ValueError("attempt_changed")
            if self.state not in ("needs_reference", "waiting_bridge", "failed"):
                raise ValueError("attempt_changed")
            self.attempt = uuid.uuid4().hex
            self.state, self.seed, self.details = "waiting_bridge", "rear_left", {}
            self.wake.set()

    def cancel_for_setup(self):
        with self.lock:
            if self.state in (
                "starting",
                "needs_reference",
                "waiting_bridge",
                "checking",
                "failed",
            ):
                self.state, self.seed, self.details = "setup", None, {}
                self.attempt = uuid.uuid4().hex
                self.wake.set()

    def _active(self):
        rig = self.rig
        if (
            rig._closed
            or self.hardware is None
            or any(
                a is not b
                for a, b in zip(
                    self.hardware, (rig.arm, rig.cam, rig.calibration), strict=True
                )
            )
        ):
            raise RuntimeError("reference_cancelled")
        if self.tasks is not None and self.tasks.snapshot()["current"] is not None:
            raise RuntimeError("task_active")

    def _watch(self):
        try:
            while True:
                with self.lock:
                    if self.state in ("setup", "unavailable", "ready"):
                        return
                    waiting = self.state == "waiting_bridge"
                if self.rig._closed:
                    return
                if waiting and self.phone.displayed("bridge"):
                    self._try_check()
                self.wake.wait(0.5)
                self.wake.clear()
        except Exception:
            log.exception("Startup reference monitor stopped")
            with self.lock:
                if self.state != "setup":
                    self.state, self.details = (
                        "unavailable",
                        {"error": "hardware_unavailable"},
                    )

    def _try_check(self):
        from entity.entity.startup_reference import (
            StartupReferenceError,
            verify_startup_offset,
        )

        rig = self.rig
        with rig.try_locked(0) as acquired:
            if not acquired:
                return
            with self.lock:
                if (
                    self.state != "waiting_bridge"
                    or self.calib.screen_dimension is None
                    or not self.phone.displayed("bridge")
                ):
                    return
                self.state = "checking"
                seed = self.seed

            def check_active():
                try:
                    self._active()
                except RuntimeError as exc:
                    raise StartupReferenceError(str(exc)) from exc
                with self.lock:
                    if self.state != "checking":
                        raise StartupReferenceError("reference_cancelled")

            result = {}
            try:
                check_active()
                # Commit before any G92, XY or touch. A power loss now always
                # requires explicit placement, even across a different OS boot.
                self._record("checking")
                if seed == "park" and not rig.restore_park_origin():
                    raise RuntimeError("reference_cancelled")
                result = verify_startup_offset(
                    rig, self.calib, self.phone, check_active=check_active
                )
                check_active()
                if not rig.origin_pinned or rig.park() is None:
                    raise RuntimeError("hardware_unavailable")
                check_active()
                self.controller.settle_camera_locked(park_for_camera=False)
                self._record("ready", result)
                check_active()
                with self.lock:
                    if self.state != "checking":
                        raise RuntimeError("reference_cancelled")
                    rig.mark_ready()
                    if not rig.ready:
                        raise RuntimeError("hardware_unavailable")
                    self.state, self.details = "ready", dict(result)
            except Exception as exc:
                rig.invalidate_reference()
                code = (
                    str(exc)
                    if isinstance(exc, StartupReferenceError)
                    or str(exc)
                    in ("reference_cancelled", "task_active", "hardware_unavailable")
                    else "hardware_unavailable"
                )
                log.warning("Startup reference check stopped: %s", code, exc_info=True)
                details = dict(result)
                if isinstance(exc, StartupReferenceError):
                    details.update(exc.measurements)
                details["error"] = code
                self._record("failed", details)
                with self.lock:
                    if self.state != "setup":
                        self.state, self.details = "failed", details
                        self.seed, self.attempt = None, uuid.uuid4().hex


def register_reference(mcp, rig):
    @mcp.custom_route("/entity/api/reference", methods=["GET", "POST"])
    async def reference(request):
        reference = getattr(rig, "reference_check", None)
        headers = {"Cache-Control": "no-store"}
        if reference is None:
            return JSONResponse(
                {"state": "unavailable", "error": "startup_disabled"}, headers=headers
            )
        if request.method == "POST":
            try:
                reference.confirm(await request.json())
            except ValueError as exc:
                key = (
                    "attempt_changed"
                    if str(exc) == "attempt_changed"
                    else "invalid_action"
                )
                return JSONResponse(
                    {"error": key},
                    status_code=409 if key == "attempt_changed" else 400,
                    headers=headers,
                )
        return JSONResponse(await asyncio.to_thread(reference.status), headers=headers)
