"""Calibration workflow for Entity.

The calibration pipeline that maps screen coordinates (0-1) to
GRBL mm and camera pixels. Uses hardware (arm + camera) and vision
(red/orange dot detection) to compute affine transforms.
"""

from entity.core.calibration.state import Calibration
from entity.core.calibration.transforms import (
    PARK_PCT,
    ScreenTransforms,
    ViewportShift,
)

__all__ = ["PARK_PCT", "Calibration", "ScreenTransforms", "ViewportShift"]
