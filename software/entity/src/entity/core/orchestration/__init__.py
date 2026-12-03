"""Orchestration layer for Entity.

Three parts, one lock: :class:`HardwareRig` owns devices, calibration,
lifecycle, and the busy lock; :class:`Perception` owns detectors and
frame acquisition; :class:`Entity` is the facade composing both and
exposing the agent-facing tool operations. Image-output helpers
(drawing, encoding, watermarking) live in entity.core.vision.render.
"""

from entity.core.orchestration.observation import GestureResult, ViewResult
from entity.core.orchestration.orchestrator import Entity
from entity.core.orchestration.perception import Perception
from entity.core.orchestration.rig import HardwareRig

__all__ = ["GestureResult", "HardwareRig", "Perception", "Entity", "ViewResult"]
