"""
Calibration results — `ScreenTransforms` (and the `ViewportShift` re-export).

- `ScreenTransforms` holds the final affine matrices produced by the
  calibration plan: screen 0-1 → GRBL mm and screen 0-1 →
  camera 0-1. These enable coordinate-based tapping.

- `ViewportShift` (produced by `measure_viewport_shift()` in
  `viewport.py`) now lives in `entity.core.geometry` — the
  shared render↔measure contract both bridge and calibration import —
  and is re-exported here so existing importers keep working.

Hardware-orchestration helpers that *use* these transforms (like
edge-trace verification) live in the calibration step modules —
see the `calibrate.py` facade for the map.
"""

import dataclasses
import math

import numpy as np

from entity.core.calibration.projection import project_points

# Re-exported from core.geometry (its true home) so existing
# importers — `from ...transforms import ViewportShift` — keep working.
# The redundant alias marks it an intentional re-export.
from entity.core.geometry import ViewportShift as ViewportShift
from entity.core.geometry import apply_affine, invert_affine

# The canonical off-phone resting spot, in screen-pct (0-1; off-phone values
# allowed): left of the screen, slightly above the top edge. Clean shutdown
# uses this reference. During camera observations the rig can use other corners.
PARK_PCT = (-0.1, -0.05)


@dataclasses.dataclass
class ScreenTransforms:
    """Stores and applies grid calibration affine transforms.

    All coordinates use 0-1 decimals (0=left/top, 1=right/bottom).
    Both mappings work in normalized space:
      - pct_to_grbl:  screen 0-1 → GRBL mm
      - pct_to_cam:   screen 0-1 → camera 0-1
    Camera pixel conversion happens at the boundary via cam_size.
    """

    pct_to_grbl: np.ndarray  # (2, 3) screen 0-1 → GRBL mm
    pct_to_cam: np.ndarray  # (2, 3) screen 0-1 → camera 0-1
    cam_size: tuple[int, int]  # (width, height) of camera frame in pixels
    camera_projection: np.ndarray | None

    def __init__(
        self,
        pct_to_grbl: np.ndarray,
        pct_to_cam: np.ndarray,
        cam_size: tuple[int, int] = (1920, 1080),
        camera_projection: np.ndarray | None = None,
    ) -> None:
        self.pct_to_grbl = pct_to_grbl
        self.pct_to_cam = pct_to_cam
        self.cam_size = cam_size
        self.camera_projection = camera_projection
        self._cam_to_pct: np.ndarray | None = None  # lazy inverse cache

    def bbox_center_pct(self, bbox: list[float]) -> tuple[float, float]:
        """Compute center of a bounding box in screen coordinates (0-1)."""
        return ((bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2)

    def swipe_end_pct(
        self, bbox: list[float], direction: str, dist: float
    ) -> tuple[float, float]:
        """Compute swipe end point from bbox center + direction + distance.

        Returns end point in screen 0-1, clamped to stay on screen.
        direction: 'up' | 'down' | 'left' | 'right' — stylus motion.
        dist: screen-fraction distance (e.g. 0.1, 0.3, 0.5).
        """
        cx, cy = self.bbox_center_pct(bbox)
        if direction == "up":
            ex, ey = cx, cy - dist
        elif direction == "down":
            ex, ey = cx, cy + dist
        elif direction == "left":
            ex, ey = cx - dist, cy
        elif direction == "right":
            ex, ey = cx + dist, cy
        else:
            raise ValueError(f"direction must be up/down/left/right, got {direction!r}")
        return (max(0.0, min(1.0, ex)), max(0.0, min(1.0, ey)))

    def pct_to_grbl_mm(self, x: float, y: float) -> tuple[float, float]:
        """Convert screen coordinate (0-1) to GRBL mm."""
        return apply_affine(self.pct_to_grbl, x, y)

    def pct_to_cam_pixel(self, x: float, y: float) -> tuple[int, int]:
        """Convert screen coordinate (0-1) to camera pixel."""
        if self.camera_projection is None:
            cx, cy = apply_affine(self.pct_to_cam, x, y)
        else:
            cx, cy = project_points(self.camera_projection, [(x, y)])[0]
        w, h = self.cam_size
        return (int(cx * w), int(cy * h))

    def cam_to_pct(self) -> np.ndarray:
        """Cached camera → glass map for every OCR corner in this camera frame."""
        if self._cam_to_pct is None:
            self._cam_to_pct = (
                np.linalg.inv(self.camera_projection)
                if self.camera_projection is not None
                else invert_affine(self.pct_to_cam)
            )
        return self._cam_to_pct

    def pixel_to_pct(self, px_x: int, px_y: int) -> tuple[float, float]:
        """Convert camera pixel to screen coordinate (0-1)."""
        w, h = self.cam_size
        if self.camera_projection is None:
            return apply_affine(self.cam_to_pct(), px_x / w, px_y / h)
        x, y = project_points(self.cam_to_pct(), [(px_x / w, px_y / h)])[0]
        return float(x), float(y)

    def bbox_to_pixel_rect(
        self, bbox: list[float], *, affine_reference=False
    ) -> tuple[tuple[int, int], tuple[int, int]]:
        """Enclose all four bbox corners in a camera pixel rectangle.

        Rotation or shear can put the extrema at any corner. Round outward
        to retain edge pixels; the image consumer clamps to its frame bounds.
        """
        left, top, right, bottom = bbox
        matrix = self.camera_projection
        if matrix is None or affine_reference:
            matrix = self.pct_to_cam
        corners = project_points(matrix, [(left, top), (right, top), (right, bottom), (left, bottom)])
        xs, ys = zip(*corners, strict=True)
        w, h = self.cam_size
        return (
            (math.floor(min(xs) * w), math.floor(min(ys) * h)),
            (math.ceil(max(xs) * w), math.ceil(max(ys) * h)),
        )
