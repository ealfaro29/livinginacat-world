"""Physical device control for Entity.

GRBL stylus arm, OpenCV camera, and AssistiveTouch screenshot pipeline.
Knows nothing about the bridge, calibration, orchestration, or server
layers (enforced by tests/test_architecture.py). Two leaf dependencies
are deliberate: the exposure/focus policies consume ``core.vision``'s
pure quality metrics, and coordinate contracts come from
``core.geometry``.
"""

from entity.core.hardware.arm import StylusArm
from entity.core.hardware.camera import Camera
from entity.core.hardware.grbl import detect_grbl
from entity.core.hardware.iphone import AssistiveTouch
from entity.core.hardware.solenoid import Solenoid

__all__ = [
    "StylusArm",
    "Solenoid",
    "Camera",
    "AssistiveTouch",
    "detect_grbl",
]
