"""PageState — coordinates mode switching between bridge and calibration."""

import logging
import re
import secrets
import threading
import time
from collections import deque

from entity.core.bridge.calib import CalibrationState
from entity.core.bridge.state import CAL_UPLOAD_WINDOW_SECONDS, BridgeState

log = logging.getLogger(__name__)


class PageState:
    """Coordinates mode switching between calibration and bridge on one page.

    The phone runs a single page that can display calibration UI or bridge UI.
    The server controls which mode is active.
    """

    def __init__(self, bridge: BridgeState, cal: CalibrationState):
        self.bridge = bridge
        self.cal = cal
        self.lock = threading.Lock()
        self.mode: str = "bridge"  # "calibrate" or "bridge"
        # A pending one-use challenge dates the actual frame, including network
        # delays. A previous process, mode, phase or hidden page cannot renew it.
        self._challenges = deque(maxlen=32)
        self._hidden_views = deque(maxlen=32)
        self._display = None

    def set_mode(self, mode: str, phase: str | None = None, **phase_kwargs):
        with self.lock:
            if mode == "calibrate" and phase:
                # Validate the phase BEFORE flipping the mode: set_phase
                # raises on an unknown phase, and a mode already mutated
                # would strand the phone page in calibrate with a stale
                # phase and no upload arming (UI vanishes until the next
                # valid switch).
                self.cal.set_phase(phase, **phase_kwargs)
            self._challenges.clear()
            self._display = None
            if self.mode != mode:
                self.mode = mode
                log.info(f"Phone mode → {mode}")
            if mode == "calibrate":
                # Calibration asks the user to tap AssistiveTouch once;
                # open the upload window right away so an eager upload —
                # even one sent before the step's button is pressed —
                # is accepted instead of 403'd.
                self.bridge.arm_upload(CAL_UPLOAD_WINDOW_SECONDS)
            else:
                # Returning to bridge mode re-arms the touch gate: the
                # phase gate on /api/bridge/touch only rejects while
                # "idle", and without this reset the last step's phase
                # ("center", "dot", …) would leave the gate open for the
                # rest of the server's life.
                self.cal.set_phase("idle")

    def get_state(self) -> dict:
        """Unified state for the phone page poll."""
        with self.lock:
            return self._state()

    def _state(self) -> dict:
        mode = self.mode
        state: dict[str, object] = {"mode": mode}
        state["has_device_info"] = self.cal.screen_dimension is not None
        if mode == "calibrate":
            state.update(self.cal.get_state())
        else:
            # The queued text rides the poll ON PURPOSE: the phone must
            # display it so the operator can see what's about to be pasted
            # and verify the paste matches. Like clipboard-fetch, this
            # exposes the text to clients on the trusted LAN (see
            # core/server/planes.py).
            state.update(self.bridge.clipboard_state())
        return state

    def poll_view(self, viewer: str, shown: str, gone: str) -> dict:
        """Issue and consume short-lived painted-frame challenges on the existing poll."""
        with self.lock:
            state = self._state()
            if re.fullmatch(r"[0-9a-f]{24}", gone):
                self._hidden_views.append(gone)
                if self._display and self._display[0] == gone:
                    self._display = None
            if (
                not re.fullmatch(r"[0-9a-f]{24}", viewer)
                or viewer in self._hidden_views
            ):
                return state
            phase = (state["mode"], state.get("phase_id"))
            now = time.monotonic()
            self._acknowledge(viewer, shown, phase, now)
            token = secrets.token_hex(12)
            self._challenges.append((token, viewer, phase, now))
            state["view_challenge"] = token
            return state

    def acknowledge_view(self, viewer: str, shown: str) -> None:
        """Accept a painted socket frame without minting a second challenge."""
        with self.lock:
            if not viewer or viewer in self._hidden_views:
                return
            state = self._state()
            phase = (state["mode"], state.get("phase_id"))
            self._acknowledge(viewer, shown, phase, time.monotonic())

    def _acknowledge(self, viewer: str, shown: str, phase: tuple, now: float) -> None:
        for challenge in reversed(self._challenges):
            token, owner, target, issued = challenge
            if now - issued > 2.0:
                break
            if token == shown and owner == viewer and target == phase:
                self._display = (viewer, phase, issued)
                self._challenges.remove(challenge)
                break

    def displayed(
        self, mode: str, phase_id: int | None = None, *, viewer: str | None = None
    ) -> bool:
        """True only for a recent acknowledgement of this exact mounted iPhone view."""
        with self.lock:
            if self.mode != mode or not self._display:
                return False
            if mode == "calibrate" and (
                type(phase_id) is not int
                or self.cal.get_state().get("phase_id") != phase_id
            ):
                return False
            owner, target, issued = self._display
            return (
                (viewer is None or owner == viewer)
                and target == (mode, phase_id)
                and time.monotonic() - issued <= 2.0
            )
