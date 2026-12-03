"""Private single-Home enrollment. Motor coordinates come from live calibration."""

import base64
import hashlib
import json
import math
import os
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path

import cv2
import numpy as np

from entity.common import paths
from entity.common.bbox import center_of
from entity.core.vision.preprocess import rectify_phone_crop, screen_to_crop_affine
from entity.entity.home_shortcuts import (
    CENTERS,
    HOME_ROWS,
    canonical_label,
    dark_tiles,
    glyph_color_matches,
    glyph_hue,
    nearby_tile,
)

_FILE = "shortcuts-home.v2.json"
_OPTICAL_FILE = "shortcuts-home-optical.v2.json"
_SCHEMA = "entity.single-home.v2"
_SIZE = (240, 520)


def _digest(payload):
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def _geometry(directory):
    cal = json.loads((directory / "bundle.json").read_bytes())
    dimension = cal["screen_dimension"]
    width, height = dimension["width"], dimension["height"]
    if type(width) is not int or type(height) is not int or not 0 < width < height:
        raise ValueError("expected a portrait phone")
    w, h = cal["cam_size"]
    if not all(type(n) is int and n > 0 for n in (w, h)):
        raise ValueError("invalid camera size")
    mapping, (cw, ch) = screen_to_crop_affine(cal["pct_to_cam"], (w, h))
    if min(cw, ch) < 64 or abs(np.linalg.det(mapping[:, :2])) < 0.01:
        raise ValueError("invalid camera crop")
    optics = _digest([cal["pct_to_cam"], cal["cam_size"], cal.get("cam_rotation")])
    return [str(directory.resolve().parent), [width, height]], mapping, cw / ch, optics


def _image(frame):
    return (
        isinstance(frame, np.ndarray)
        and frame.dtype == np.uint8
        and frame.ndim == 3
        and frame.shape[2] == 3
        and min(frame.shape[:2]) >= 64
    )


def _rectify(frame, mapping, aspect):
    if not _image(frame) or abs((frame.shape[1] / frame.shape[0]) / aspect - 1) > 0.035:
        return None
    return rectify_phone_crop(frame, mapping, _SIZE)


def _points(points):
    if not isinstance(points, dict) or set(points) != set(CENTERS):
        raise ValueError("incomplete single Home layout")
    for name, (x, y) in points.items():
        if any(type(n) not in (int, float) or not math.isfinite(n) for n in (x, y)):
            raise ValueError("invalid Home center")
        ex, ey = CENTERS[name]
        if abs(x - ex) > 0.045 or abs(y - ey) > 0.027:
            raise ValueError("unexpected icon location on Home")


def _luma(image):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    # Exclude dynamic/private system items from the stored reference.
    gray[: round(0.072 * gray.shape[0])] = 0
    gray[round(0.978 * gray.shape[0]) :] = 0
    return gray


def _score(current, ref, x, y, w, h, offset, slack):
    """Compare the actual glyph/caption, allowing a small optical registration error."""
    dx, dy = offset
    reference = ref[y : y + h, x : x + w]
    if reference.std() < 4:
        return 0.0
    search = current[
        y + dy - slack : y + dy + h + slack, x + dx - slack : x + dx + w + slack
    ]
    if search.shape[0] < h or search.shape[1] < w or search.std() < 4:
        return 0.0
    return cv2.minMaxLoc(cv2.matchTemplate(search, reference, cv2.TM_CCOEFF_NORMED))[1]


def _alignment(points, markers):
    """Fit all 14 neighboring tiles, retaining small, consistent residuals only."""
    _points(markers)
    src = np.array([points[name] for name in CENTERS], dtype=float)
    dst = np.array([markers[name] for name in CENTERS], dtype=float)
    h, _ = cv2.findHomography(src, dst)
    if h is None or not np.isfinite(h).all():
        raise ValueError("invalid optical registration")
    fitted = cv2.perspectiveTransform(src[:, None, :], h)[:, 0, :]
    if np.max(np.linalg.norm((fitted - dst) * _SIZE, axis=1)) > 2.5:
        raise ValueError("Home icons moved independently")
    # Bound the entire screen, including its corners; never use this transform for motion.
    corners = np.array([[[0.0, 0.0], [0.0, 1.0], [1.0, 0.0], [1.0, 1.0]]])
    if np.max(np.abs(cv2.perspectiveTransform(corners, h) - corners)) > 0.06:
        raise ValueError("optical registration exceeds Home bounds")
    return np.diag([*_SIZE, 1]) @ h @ np.diag([1 / _SIZE[0], 1 / _SIZE[1], 1])


def _align(image, transform):
    if transform is None:
        return image
    return cv2.warpPerspective(
        image, transform, _SIZE, flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
    )


def _tile(x, y):
    return (x - 0.081, y - 0.038, x + 0.081, y + 0.038)


def _bright_glyphs(image):
    # A blue cast on the dark tile can outnumber pixels in the colored symbol.
    # Mask only for hue sampling; registration and templates see the original.
    bright = image.copy()
    bright[image.max(axis=2) < 85] = 0
    return bright


# These glyphs drift toward blue together as the camera changes its white balance.
# The two system Shortcuts have near-identical glyphs and retain their exact hue bands.
_WARM_SHORTCUTS = ("SearchGram", "ProfileGram", "SearchTube")


def _warm_hue_offset(image, tiles, hues):
    if not hues or not all(name in hues for name in _WARM_SHORTCUTS):
        return 0
    shifts = []
    for name in _WARM_SHORTCUTS:
        sampled = glyph_hue(image, tiles[name], name)
        if sampled is None:
            return 0
        shifts.append((sampled - hues[name] + 90) % 180 - 90)
    low, mid, high = sorted(shifts)
    # Require independent confirmation from the red and both pink controls;
    # preserve the original four-bin (8°) per-glyph check around the corrected hue.
    if (
        high - low <= 7
        and abs(mid) >= 3
        and (2 <= low <= high <= 10 or -10 <= low <= high <= -2)
    ):
        return mid
    return 0


def _clipboard_color_matches(image, tiles, hues, warm_offset):
    """Allow the adjacent blue shortcuts to drift only when the rest of Home agrees."""
    if (
        not warm_offset
        or not hues
        or "Clipboard" not in hues
        or "SS Upload" not in hues
    ):
        return False
    clip, upload = (glyph_hue(image, tiles[n], n) for n in ("Clipboard", "SS Upload"))
    if clip is None or upload is None:
        return False
    original_clip, original_upload = hues["Clipboard"], hues["SS Upload"]
    # These two blues are close and have the same symbol. Insist on the original
    # ordering, a separable measured hue, and the unchanged strict Upload band.
    if not (
        (original_clip - original_upload) * (clip - upload) > 0
        and abs(original_clip - original_upload) >= 3
        and abs(clip - upload) >= 3
        and (upload - original_upload) * warm_offset > 0
        and abs(upload - original_upload) <= 4
        and abs((clip - original_clip) - warm_offset) <= 2
        and glyph_color_matches(image, tiles["SS Upload"], "SS Upload", original_upload)
    ):
        return False
    return glyph_color_matches(
        image, tiles["Clipboard"], "Clipboard", (original_clip + warm_offset) % 180
    )


@dataclass(frozen=True)
class ShortcutMemory:
    points: dict
    reference: np.ndarray
    mapping: np.ndarray
    aspect: float
    correction: np.ndarray | None = None
    hues: dict | None = None
    native_revision: str | None = None
    bright_glyphs: bool = False

    def icon_box(self, label):
        name = canonical_label(label)
        if name is None:
            return None
        x, y = self.points[name]
        return (x - 0.012, y - 0.009, x + 0.012, y + 0.009)

    def matches(self, frame):
        return self._matches(frame, check_colors=True)

    def matches_structure(self, frame):
        """Check the full template for callers that independently corroborate icon identity."""
        return self._matches(frame, check_colors=False)

    def _matches(self, frame, *, check_colors):
        image = _rectify(frame, self.mapping, self.aspect)
        return image is not None and self._matches_glass(
            _align(image, self.correction), check_colors=check_colors
        )

    def _matches_glass(self, image, *, check_colors=True):
        current = _luma(image)
        height, width = current.shape
        # Align once across the grid. Match each glyph separately to reject a
        # reordered icon even when the background and the other 13 still agree.
        margin = 5
        y0, y1 = round(0.079 * height), round(0.968 * height)
        reference = self.reference[y0:y1, margin:-margin]
        scores = cv2.matchTemplate(
            current[y0 - margin : y1 + margin], reference, cv2.TM_CCOEFF_NORMED
        )
        _, peak, _, (dx, dy) = cv2.minMaxLoc(scores)
        if peak < 0.78:
            return False
        offset = (dx - margin, dy - margin)
        # A permission sheet/popup in the empty rows can leave every icon intact.
        blank = self.reference[
            round(0.20 * height) : round(0.424 * height), margin:-margin
        ]
        ox, oy = offset
        actual = current[
            round(0.20 * height) + oy : round(0.424 * height) + oy,
            margin + ox : width - margin + ox,
        ]
        delta = actual.astype(float) - blank
        if np.mean(np.abs(delta - np.median(delta)) > 30) > 0.12:
            return False
        tiles = {
            name: _tile(x + ox / width, y + oy / height)
            for name, (x, y) in self.points.items()
        }
        colors = _bright_glyphs(image) if check_colors and self.bright_glyphs else image
        warm_offset = _warm_hue_offset(colors, tiles, self.hues) if check_colors else 0
        shifted_clipboard = False
        for name, (x, y) in self.points.items():
            cx, cy = round(x * width), round(y * height)
            tile = tiles[name]
            optical_hue = self.hues.get(name) if self.hues else None
            if check_colors:
                matches_color = glyph_color_matches(colors, tile, name, optical_hue)
                if not matches_color and warm_offset and name in _WARM_SHORTCUTS and optical_hue is not None:
                    matches_color = glyph_color_matches(
                        colors, tile, name, (optical_hue + warm_offset) % 180
                    )
                if (not matches_color and self.bright_glyphs and name == "Clipboard"
                    and _clipboard_color_matches(colors, tiles, self.hues, warm_offset)):
                    shifted_clipboard = matches_color = True
                if not matches_color:
                    return False
            if (
                _score(current, self.reference, cx - 15, cy - 15, 30, 30, offset, 3)
                < 0.62
            ):
                return False
            if name not in HOME_ROWS[-1] and (
                _score(current, self.reference, cx - 23, cy + 21, 46, 12, offset, 3)
                < 0.45
            ):
                return False
        if shifted_clipboard:
            # This exception uses two similar glyphs. Check both captions and
            # shapes at their registered positions to a higher standard.
            for name in ("Clipboard", "SS Upload"):
                x, y = self.points[name]
                cx, cy = round(x * width), round(y * height)
                if (
                    _score(current, self.reference, cx - 15, cy - 15, 30, 30, offset, 3)
                    < 0.85
                    or _score(
                        current, self.reference, cx - 23, cy + 21, 46, 12, offset, 3
                    )
                    < 0.80
                ):
                    return False
        return True


def load_shortcut_memory(directory: Path | None = None):
    """Load only the current single-Home format, never the retired second-page map."""
    directory = directory or paths.calibration_dir()
    try:
        path = directory / "home-views" / _FILE
        if path.stat().st_size > 240_000:
            return None
        bundle = json.loads(path.read_bytes())
        payload = bundle["layout"]
        if _digest(payload) != bundle["sha256"] or payload["schema"] != _SCHEMA:
            return None
        binding, mapping, aspect, optics = _geometry(directory)
        if payload["device"] != binding:
            return None
        points = payload["centers"]
        _points(points)
        raw = base64.b64decode(payload["luma"], validate=True)
        reference = np.frombuffer(raw, np.uint8).reshape(_SIZE[::-1])
        native = ShortcutMemory(
            points, reference, mapping, aspect, native_revision=bundle["sha256"]
        )
        return _load_optical(
            path.with_name(_OPTICAL_FILE), native, bundle["sha256"], optics
        )
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        return None


def _load_optical(path, native, native_digest, optics):
    try:
        if path.stat().st_size > 240_000:
            return native
        bundle = json.loads(path.read_bytes())
        payload = bundle["layout"]
        if (
            _digest(payload) != bundle["sha256"]
            or payload["native"] != native_digest
            or (optics is not None and payload["optics"] != optics)
            or payload.get("sampling") not in (None, "bright-glyphs-v1")
        ):
            return native
        correction = _alignment(native.points, payload["markers"])
        hues = payload["hues"]
        if (
            not isinstance(hues, dict)
            or not set(hues) <= CENTERS.keys()
            or not all(type(x) is int and 0 <= x < 180 for x in hues.values())
        ):
            return native
        data = base64.b64decode(payload["luma"], validate=True)
        ref = np.frombuffer(data, np.uint8).reshape(_SIZE[::-1])
        return replace(
            native, reference=ref, correction=correction, hues=hues,
            bright_glyphs=payload.get("sampling") == "bright-glyphs-v1",
        )
    except (OSError, ValueError, KeyError, TypeError, OverflowError, cv2.error):
        return native


def _camera_enrollment(memory, native, observed, *, previous_hues=None):
    tiles = dark_tiles(observed)
    markers = {}
    for name, center in memory.points.items():
        measured = center_of(nearby_tile(tiles, center))
        if measured is None:
            raise ValueError("camera does not corroborate all Home icons")
        markers[name] = list(measured)
    correction = _alignment(memory.points, markers)
    observed = _align(observed, correction)
    native_colors = _bright_glyphs(native) if memory.bright_glyphs else native
    colors = _bright_glyphs(observed) if memory.bright_glyphs else observed
    hues = {}
    for name, center in memory.points.items():
        tile = _tile(*center)
        expected = glyph_hue(native_colors, tile, name)
        if expected is None:
            if memory.bright_glyphs and glyph_hue(native, tile, name) is not None:
                raise ValueError(f"insufficient bright native glyph: {name}")
            continue
        measured = glyph_hue(colors, tile, name)
        if measured is None:
            raise ValueError(f"camera does not corroborate Home icon color: {name}")
        difference = abs((measured - expected + 90) % 180 - 90)
        # Just outside the native tolerance, require an independent hue learned
        # from the exact same native layout on this phone before it was moved.
        prior = (previous_hues or {}).get(name)
        if difference > 22 and (
            difference > 25 or prior is None or abs((measured - prior + 90) % 180 - 90) > 10
        ):
            raise ValueError(f"camera does not corroborate Home icon color: {name}")
        hues[name] = measured
    # The native glyph and caption of every icon must match before teaching
    # optical appearance. A camera image can never teach new tap coordinates.
    candidate = replace(memory, correction=correction, hues=hues)
    if not candidate._matches_glass(observed):
        raise ValueError("camera does not corroborate this Home layout")
    return replace(candidate, reference=_luma(observed)), markers


def _native_layout(directory, native_bgr):
    """Measure the tiles on an operator-identified iOS screenshot in logical glass axes.

    If a current cropped camera frame is supplied, corroborate the screenshot
    against it, then store the real optical appearance for subsequent comparisons.
    """
    binding, mapping, aspect, optics = _geometry(directory)
    width, height = binding[1]
    if (
        not _image(native_bgr)
        or abs((native_bgr.shape[1] / native_bgr.shape[0]) / (width / height) - 1)
        > 0.02
    ):
        raise ValueError("screenshot must contain the entire native portrait display")
    boxes = dark_tiles(native_bgr)
    centers = {}
    for name, expected in CENTERS.items():
        box = nearby_tile(boxes, expected)
        if box is None or not glyph_color_matches(native_bgr, box, name):
            raise ValueError(f"missing or unexpected Home icon: {name}")
        center = center_of(box)
        assert center is not None  # nearby_tile checked the detected center.
        centers[name] = [round(n, 6) for n in center]
    _points(centers)
    native = cv2.resize(native_bgr, _SIZE, interpolation=cv2.INTER_AREA)
    memory = ShortcutMemory(centers, _luma(native), mapping, aspect)
    if not memory._matches_glass(native):
        raise ValueError("Home glyphs or captions are unclear")
    payload = {
        "schema": _SCHEMA,
        "device": binding,
        "centers": centers,
        "luma": base64.b64encode(memory.reference.tobytes()).decode("ascii"),
    }
    return memory, native, payload, optics


def _optical_payload(memory, markers, revision, optics):
    optical = {
        "native": revision,
        "optics": optics,
        "markers": markers,
        "hues": memory.hues,
        "luma": base64.b64encode(memory.reference.tobytes()).decode("ascii"),
    }
    if memory.bright_glyphs:
        optical["sampling"] = "bright-glyphs-v1"
    return optical


def enroll_native_shortcut_memory(directory: Path, native_bgr, *, camera_frame=None):
    memory, native, payload, optics = _native_layout(directory, native_bgr)
    output = directory / "home-views" / _FILE
    if camera_frame is not None:
        observed = _rectify(camera_frame, memory.mapping, memory.aspect)
        if observed is None:
            raise ValueError("camera does not corroborate this Home layout")
        memory, markers = _camera_enrollment(memory, native, observed)
        optical = _optical_payload(memory, markers, _digest(payload), optics)
        _store(output.with_name(_OPTICAL_FILE), optical)
    _store(output, payload)
    return memory


def enroll_optical_shortcut_memory(directory: Path, native_bgr, camera_frames, *, save=True):
    """Relearn appearance from three or more independent parked crops of the enrolled Home."""
    memory, native, payload, optics = _native_layout(directory, native_bgr)
    revision = _digest(payload)
    layout_file = directory / "home-views" / _FILE
    previous = layout_file.read_bytes()
    if json.loads(previous) != {"layout": payload, "sha256": revision}:
        raise ValueError("native screenshot must match the enrolled Home revision")
    optical_file = layout_file.with_name(_OPTICAL_FILE)
    # Only its colors are reusable across camera calibrations. Refit all
    # geometry from the new frame; the original touch centers remain native.
    previous_hues = _load_optical(optical_file, memory, revision, None).hues
    memory = replace(memory, native_revision=revision, bright_glyphs=True)
    frames = tuple(camera_frames)
    if not all(_image(frame) for frame in frames):
        raise ValueError("invalid Home camera frame")
    distinct = {hashlib.sha256(np.ascontiguousarray(frame)).digest() for frame in frames}
    if len(distinct) < 3:
        raise ValueError("three independently acquired Home frames are required")
    observed = _rectify(frames[0], memory.mapping, memory.aspect)
    if observed is None:
        raise ValueError("camera does not corroborate this Home layout")
    learned, markers = _camera_enrollment(memory, native, observed, previous_hues=previous_hues)
    if not all(learned.matches(frame) for frame in frames):
        raise ValueError("camera frames disagree on the enrolled Home layout")
    if save:
        if layout_file.read_bytes() != previous or _geometry(directory)[3] != optics:
            raise ValueError("Home enrollment or calibration changed")
        _store(optical_file, _optical_payload(learned, markers, revision, optics))
    return learned


def _store(output, payload):
    output.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=output.parent, delete=False, mode="w") as temp:
        try:
            json.dump(
                {"layout": payload, "sha256": _digest(payload)}, temp, allow_nan=False
            )
            temp.flush()
            os.fsync(temp.fileno())
            os.replace(temp.name, output)
        finally:
            Path(temp.name).unlink(missing_ok=True)
