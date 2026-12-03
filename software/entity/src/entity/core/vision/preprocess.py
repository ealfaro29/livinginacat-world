"""Shared frame preprocessing — grayscale/HSV/blur/resize/crop stages.

Every vision module used to re-implement these conversions inline; this
is the one home, so a camera- or codec-level change is a one-place
edit. Parameters deliberately stay per-caller — detection thresholds
elsewhere (change-diff noise floors, blur gates) are tuned against the
exact kernel and size their caller passes, so this module deduplicates
the code, never the tuning. The one exception is `crop_to_phone_screen`'s
view cap, which defaults to ``CONFIG.compact.max_image_edge_px``: that
number is a global LLM-payload budget, not per-caller algorithm tuning.

Two resize flavors exist because their callers normalize different
dimensions: `resize_to_max_edge` caps the long edge (vision-token cap on
cropped views), `resize_to_width` pins the width (sharpness scores are
only comparable at one working width).
"""

import cv2
import numpy as np

from entity.common.config import CONFIG


def grayscale(frame: np.ndarray) -> np.ndarray:
    """BGR → single-channel gray; frames already gray pass through."""
    return cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame


def to_hsv(frame: np.ndarray) -> np.ndarray:
    """BGR → HSV."""
    return cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)


def gaussian_blur(frame: np.ndarray, ksize: int) -> np.ndarray:
    """Square Gaussian blur with auto sigma — kills sensor noise and
    sub-pixel wobble before differencing. Callers pass their tuned
    kernel size; there is no shared default on purpose."""
    return cv2.GaussianBlur(frame, (ksize, ksize), 0)


def resize_to_max_edge(frame: np.ndarray, max_edge: int) -> np.ndarray:
    """Downscale so the long edge is at most ``max_edge`` (aspect kept,
    INTER_AREA); smaller frames pass through untouched."""
    if max_edge <= 0:
        raise ValueError("max_edge must be positive")
    long_edge = max(frame.shape[:2])
    if long_edge <= max_edge:
        return frame
    new_size = (
        max(1, frame.shape[1] * max_edge // long_edge),
        max(1, frame.shape[0] * max_edge // long_edge),
    )
    return cv2.resize(frame, new_size, interpolation=cv2.INTER_AREA)


def resize_to_width(frame: np.ndarray, width: int) -> np.ndarray:
    """Downscale so the width is at most ``width`` (aspect kept,
    INTER_AREA); narrower frames pass through untouched — upscaling
    would interpolation-smooth genuinely sharp pixels into false blur."""
    if width <= 0:
        raise ValueError("width must be positive")
    h, w = frame.shape[:2]
    if w <= width:
        return frame
    return cv2.resize(
        frame, (width, max(1, round(h * width / w))), interpolation=cv2.INTER_AREA
    )


def phone_screen_crop_box(
    frame: np.ndarray, transforms, *, affine_reference: bool = False
) -> tuple[int, int, int, int] | None:
    """Camera pixel rectangle (left, top, right, bottom) enclosing the phone screen.

    Returns None if calibration is missing or the rectangle degenerates
    after clamping to frame bounds.
    """
    if transforms is None:
        return None
    glass = [0.0, 0.0, 1.0, 1.0]
    if affine_reference and isinstance(getattr(transforms, "camera_projection", None), np.ndarray):
        (x0, y0), (x1, y1) = transforms.bbox_to_pixel_rect(glass, affine_reference=True)
    else:
        (x0, y0), (x1, y1) = transforms.bbox_to_pixel_rect(glass)
    h, w = frame.shape[:2]
    left, right = max(0, min(x0, x1)), min(w, max(x0, x1))
    top, bottom = max(0, min(y0, y1)), min(h, max(y0, y1))
    if right <= left or bottom <= top:
        return None
    return (left, top, right, bottom)


def screen_to_crop_affine(camera, cam_size):
    """Map normalized glass to the actual axis-aligned phone crop (both 0–1)."""
    w, h = cam_size
    camera = np.asarray(camera, dtype=float)
    if camera.shape != (2, 3) or not np.isfinite(camera).all() or min(w, h) <= 0:
        raise ValueError("Invalid camera calibration")
    # Use the same outward rounding and camera bounds as phone_screen_crop_box.
    corners = camera @ np.array([[0, 1, 1, 0], [0, 0, 1, 1], [1, 1, 1, 1]])
    corners *= np.array([[w], [h]])
    left, top = np.maximum(0, np.floor(corners.min(axis=1)))
    right, bottom = np.minimum([w, h], np.ceil(corners.max(axis=1)))
    width, height = right - left, bottom - top
    if min(width, height) <= 0:
        raise ValueError("Calibrated phone screen does not overlap the camera frame")
    mapping = np.diag([w, h]) @ camera
    mapping[:, 2] -= [left, top]
    mapping = np.diag([1 / width, 1 / height]) @ mapping
    if abs(np.linalg.det(mapping[:, :2])) < 1e-9:
        raise ValueError("Degenerate camera calibration")
    return mapping, (int(width), int(height))


def rectify_phone_crop(frame, mapping, output_size):
    """Sample a camera crop onto logical glass axes, including rotation and shear."""
    h, w = frame.shape[:2]
    width, height = output_size
    # OpenCV maps destination pixel centers to source pixel centers. The
    # calibration maps coordinates normalized by full width/height in both.
    output = np.diag([1 / width, 1 / height, 1])
    flags = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
    if mapping.shape == (3, 3):
        sampling = np.diag([w, h, 1.0]) @ mapping @ output
        return cv2.warpPerspective(frame, sampling, output_size, flags=flags)
    sampling = np.diag([w, h]) @ mapping @ output
    return cv2.warpAffine(frame, sampling, output_size, flags=flags)


def _glass_dimensions(calibration, fallback_size, max_long_edge):
    # Safari's visible viewport can exclude the status bar or bottom. Both arm
    # coordinates and screen calibration are normalized to the *screenshot*.
    shift = calibration.viewport_shift
    if shift is not None:
        width, height = shift.screenshot_width, shift.screenshot_height
    elif calibration.screen_dimension and "width" in calibration.screen_dimension:
        # A legacy bundle may know only CSS points. Keep the optical pixel
        # budget while matching that ratio instead of downsampling to CSS size.
        css_width = calibration.screen_dimension["width"]
        css_height = calibration.screen_dimension["height"]
        ratio = max(fallback_size) / max(css_width, css_height)
        width, height = css_width * ratio, css_height * ratio
    else:
        width, height = fallback_size
    if max_long_edge is None:
        max_long_edge = CONFIG.compact.max_image_edge_px
    if max_long_edge <= 0:
        raise ValueError("max_long_edge must be positive")
    scale = min(1.0, max_long_edge / max(width, height))
    return max(1, round(width * scale)), max(1, round(height * scale))


def rectify_camera_screen(frame, transforms, calibration, *, max_long_edge=None):
    """Sample the entire rotated camera frame onto normalized native screenshot coordinates."""
    if transforms is None:
        return resize_to_max_edge(frame, max_long_edge) if max_long_edge else frame
    affine = transforms.pct_to_cam
    _, fallback_size = screen_to_crop_affine(affine, frame.shape[1::-1])
    width, height = _glass_dimensions(calibration, fallback_size, max_long_edge)
    projection = transforms.camera_projection
    return rectify_phone_crop(frame, affine if projection is None else projection, (width, height))


def rectify_camera_crop(frame, transforms, calibration, *, max_long_edge=None):
    """Reproject an archived affine crop; pixels beyond that rectangle are unavailable."""
    if transforms is None:
        return frame
    affine = transforms.pct_to_cam
    mapping, fallback_size = screen_to_crop_affine(affine, transforms.cam_size)
    size = _glass_dimensions(calibration, fallback_size, max_long_edge)
    projection = transforms.camera_projection
    if projection is not None:
        crop_from_sensor = np.vstack((mapping, [0, 0, 1])) @ np.linalg.inv(np.vstack((affine, [0, 0, 1])))
        mapping = crop_from_sensor @ projection
    return rectify_phone_crop(frame, mapping, size)


def crop_to_phone_screen(
    frame: np.ndarray, transforms, max_long_edge: int | None = None
) -> np.ndarray:
    """Crop to the phone-screen region and downscale to cap vision tokens.

    ``max_long_edge`` defaults to ``CONFIG.compact.max_image_edge_px`` —
    the single knob for how large an image the LLM sees. Higher-resolution
    captures (2K/4K cameras) still land on the same edge; the extra source
    pixels survive as sharpness through the INTER_AREA downscale, not as
    payload.

    Returns the frame untouched if calibration is missing. Raises ValueError
    if a calibrated screen does not overlap the frame.
    """
    if max_long_edge is None:
        max_long_edge = CONFIG.compact.max_image_edge_px
    if transforms is None:
        return frame
    box = phone_screen_crop_box(frame, transforms, affine_reference=True)
    if box is None:
        raise ValueError("Calibrated phone screen does not overlap the camera frame")
    left, top, right, bottom = box
    return resize_to_max_edge(frame[top:bottom, left:right], max_long_edge)
