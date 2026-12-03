"""
AssistiveTouch driver — control the iOS AssistiveTouch floating button.

Knows where the AT button sits on the phone screen and taps it via the arm
(single-tap → capture and upload, long-press → copy to clipboard).
Calibration and screenshot verification live in `entity.core.calibration`.
"""

import json
import logging
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from entity.common import paths
from entity.common.text import write_text_atomic
from entity.core import geometry
from entity.core.hardware.arm import StylusArm

if TYPE_CHECKING:
    from entity.core.bridge import BridgeState

log = logging.getLogger(__name__)

SCREENSHOT_TIMEOUT_SECONDS = 5.0


def _validated_button(x, y, radius_x):
    if not all(type(v) in (float, int) for v in (x, y, radius_x)):
        raise ValueError("AssistiveTouch coordinates must be numbers")
    if not (0 < x < 1 and 0 < y < 1 and 0 < radius_x < 0.25):
        raise ValueError("Invalid AssistiveTouch center or radius")
    return x, y, radius_x


def save_assistive_touch_position(
    shift: geometry.ViewportShift,
    x: float,
    y: float,
    radius_x: float,
    directory: Path | None = None,
) -> None:
    """Save a measured center and radius as fractions of the phone glass/width."""
    x, y, radius_x = _validated_button(x, y, radius_x)
    data = {
        "version": 1,
        "screen": [shift.screenshot_width, shift.screenshot_height],
        "x": x,
        "y": y,
        "radius_x": radius_x,
    }
    path = (directory or paths.calibration_dir()) / "assistive-touch.json"
    write_text_atomic(path, json.dumps(data, allow_nan=False) + "\n")


class AssistiveTouch:
    """AssistiveTouch button driver.

    Knows where the AT button is in screen 0-1 coordinates.
    Single-tap: iOS Shortcut captures and uploads the current screen.
    Long-press: iOS Shortcut fetches text and copies it to the clipboard.

    Usage:
        at = AssistiveTouch()
        at.compute_at_screen_pos(cal.viewport_shift)  # after pre-cal
        img_bytes = at.take_screenshot(arm, bridge, pct_to_grbl)
        at.long_press(arm, pct_to_grbl)       # copy queued text to clipboard
    """

    # AT button geometry (CSS viewport px) — from the shared
    # render↔measure contract, kept as class attrs for callers.
    AT_CSS_X = geometry.AT_CSS_X
    AT_CSS_Y = geometry.AT_CSS_Y
    AT_RADIUS = geometry.AT_RADIUS
    # The normal 80 ms strike intermittently misses AT on the bench rig.
    # Use the same 150 ms contact window as calibration, below a long-press.
    TAP_DURATION = 0.15

    def __init__(self) -> None:
        self.target_css = {
            "x": float(self.AT_CSS_X),
            "y": float(self.AT_CSS_Y),
            "r": float(self.AT_RADIUS),
        }
        self.at_screen: tuple[float, float] | None = None  # screenshot 0-1
        self.at_radius_screen: tuple[float, float] | None = None  # (rx, ry) in 0-1

    @property
    def ready(self) -> bool:
        """True when AT position is known and verified."""
        return self.at_screen is not None

    def overlaps_at(self, sx: float, sy: float) -> bool:
        """Check if a screen 0-1 position overlaps the AssistiveTouch button.

        Use before tapping to avoid accidentally hitting AT when aiming
        for a nearby UI element. Returns False if AT position is not set.
        """
        if self.at_screen is None or self.at_radius_screen is None:
            return False
        ax, ay = self.at_screen
        rx, ry = self.at_radius_screen
        if rx <= 0.0 or ry <= 0.0:
            return False
        # Ellipse test: ((sx-ax)/rx)^2 + ((sy-ay)/ry)^2 < 1
        return ((sx - ax) / rx) ** 2 + ((sy - ay) / ry) ** 2 < 1.0

    def swipe_crosses_at(self, cx: float, cy: float, ex: float, ey: float) -> bool:
        """True if the swipe segment (cx, cy) → (ex, ey), screen 0-1, passes
        over the AssistiveTouch button.

        Segment-vs-ellipse: scaling each axis by the button's radius maps
        the ellipse to the unit circle (and the segment to a segment), so
        the test is the segment's closest approach to the circle center.
        Checking the actual travel span — not just the start's row/column
        band — is what keeps a legitimate swipe elsewhere in the button's
        band from being blocked. Returns False if AT position is not set.
        """
        if self.at_screen is None or self.at_radius_screen is None:
            return False
        ax, ay = self.at_screen
        rx, ry = self.at_radius_screen
        if rx <= 0.0 or ry <= 0.0:
            return False  # degenerate radius — treat like an unset button
        px, py = (cx - ax) / rx, (cy - ay) / ry
        qx, qy = (ex - ax) / rx, (ey - ay) / ry
        dx, dy = qx - px, qy - py
        seg_len_sq = dx * dx + dy * dy
        if seg_len_sq == 0.0:
            return px * px + py * py < 1.0
        # Closest point on the segment to the (normalized) button center.
        t = max(0.0, min(1.0, -(px * dx + py * dy) / seg_len_sq))
        nx, ny = px + t * dx, py + t * dy
        return nx * nx + ny * ny < 1.0

    def compute_at_screen_pos(self, t: geometry.ViewportShift) -> tuple[float, float]:
        """Convert AT CSS position to screenshot 0-1 using the viewport shift.

        Must be called after the measure-viewport-shift pre-cal step has set
        cal.viewport_shift. Stores the result in self.at_screen.
        """
        self.at_screen = self.at_radius_screen = None
        try:
            saved = json.loads(
                (paths.calibration_dir() / "assistive-touch.json").read_bytes()
            )
        except FileNotFoundError:
            # Profiles from before enrollment still use their original setup target.
            sx, sy = t.css_to_pct(self.AT_CSS_X, self.AT_CSS_Y)
            rx = self.AT_RADIUS * t.dpr / t.screenshot_width
        else:
            if (
                not isinstance(saved, dict)
                or type(saved.get("version")) is not int
                or saved["version"] != 1
            ):
                raise ValueError("Invalid AssistiveTouch profile")
            if saved.get("screen") != [t.screenshot_width, t.screenshot_height]:
                raise ValueError(
                    "AssistiveTouch position belongs to a different display size"
                )
            sx, sy, rx = _validated_button(
                saved.get("x"), saved.get("y"), saved.get("radius_x")
            )
        ry = rx * t.screenshot_width / t.screenshot_height
        self.at_screen = (sx, sy)
        self.at_radius_screen = (rx, ry)
        self.target_css = {
            "x": (sx * t.screenshot_width - t.offset_x) / t.dpr,
            "y": (sy * t.screenshot_height - t.offset_y) / t.dpr,
            "r": rx * t.screenshot_width / t.dpr,
        }
        log.info(
            "AT screen position: (%.3f, %.3f), radius (%.3f, %.3f)", sx, sy, rx, ry
        )
        return self.at_screen

    def _move_to_at(
        self, arm: StylusArm, pct_to_grbl: np.ndarray
    ) -> tuple[float, float]:
        """Move arm to AT button position."""
        if self.at_screen is None:
            raise RuntimeError("AT position not set — call compute_at_screen_pos first")
        sx, sy = self.at_screen
        gx, gy = geometry.apply_affine(pct_to_grbl, sx, sy)
        arm.rapid_to(gx, gy)
        arm.wait_idle()
        return sx, sy

    def tap(self, arm: StylusArm, pct_to_grbl: np.ndarray) -> None:
        """Single-tap AT — iOS Shortcut captures and uploads the current screen."""
        sx, sy = self._move_to_at(arm, pct_to_grbl)
        arm.tap(duration=self.TAP_DURATION)
        log.info(f"AT single-tap at screen ({sx:.3f}, {sy:.3f})")

    def double_tap(self, arm: StylusArm, pct_to_grbl: np.ndarray) -> None:
        """Double-tap the AssistiveTouch button."""
        sx, sy = self._move_to_at(arm, pct_to_grbl)
        arm.double_tap()
        log.info(f"AT double-tap at screen ({sx:.3f}, {sy:.3f})")

    def long_press(self, arm: StylusArm, pct_to_grbl: np.ndarray) -> None:
        """Long-press AT — iOS Shortcut fetches bridge text to clipboard."""
        sx, sy = self._move_to_at(arm, pct_to_grbl)
        arm.long_press()
        log.info(f"AT long-press at screen ({sx:.3f}, {sy:.3f})")

    def take_screenshot(
        self,
        arm: StylusArm,
        bridge: "BridgeState",
        pct_to_grbl: np.ndarray,
        timeout: float = SCREENSHOT_TIMEOUT_SECONDS,
    ) -> bytes | None:
        """Single-tap to capture and upload the current screen, then await the image."""
        bridge.clear_screenshot()
        self.tap(arm, pct_to_grbl)
        data = bridge.wait_screenshot(timeout=timeout)
        if data is None:
            hint = bridge.connectivity_hint()
            log.warning("Screenshot upload timed out" + (f" — {hint}" if hint else ""))
        return data
