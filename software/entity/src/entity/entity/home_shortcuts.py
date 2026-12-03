"""Locate the dedicated iPhone's labeled shortcuts on its single Home Screen."""

from dataclasses import dataclass

import cv2
import numpy as np

from entity.common.bbox import center_of

# Columns and rows in the layout identified by the operator. The Dock has
# distinct names so a request for an Instagram profile never opens the app.
HOME_ROWS = (
    ("Clipboard", "SS Upload", "Entity Media", "Clean"),
    ("SearchGram", "ProfileGram", None, "Alfonsito"),
    ("SearchX", None, None, None),
    ("SearchTube", None, None, "Safari"),
    ("Instagram Dock", "WhatsApp", "X", "Photos"),
)
CENTERS = {
    name: (x, y)
    for row, y in zip(HOME_ROWS, (0.120, 0.468, 0.584, 0.700, 0.929), strict=True)
    for name, x in zip(row, (0.154, 0.385, 0.615, 0.846), strict=True)
    if name
}
# Hue of the tinted glyph on each dark shortcut tile. Hue wraps at red.
SHORTCUT_HUES = {
    "Instagram": (138, 175),
    "ProfileGram": (138, 175),
    "SearchGram": (138, 175),
    "SearchTube": (168, 12),
    "SearchX": (66, 102),
}
_HUES = {
    **SHORTCUT_HUES,
    "Clipboard": (117, 146),
    "SS Upload": (97, 127),
    "Alfonsito": (24, 51),
    "Safari": (92, 125),
    "Clean": (65, 103),
}
_ALIASES = {
    "instagram": "ProfileGram",
    "entity instagram": "ProfileGram",
    "perfil de instagram": "ProfileGram",
    "instagram profile": "ProfileGram",
    "entity screenshot": "SS Upload",
    "post screenshot": "SS Upload",
    "captura": "SS Upload",
    "entity clipboard": "Clipboard",
    "get clipboard": "Clipboard",
    "portapapeles": "Clipboard",
    "entity safari": "Safari",
    "entity instagram search": "SearchGram",
    "buscar en instagram": "SearchGram",
    "entity youtube search": "SearchTube",
    "buscar en youtube": "SearchTube",
    "entity x search": "SearchX",
    "buscar en x": "SearchX",
    "entity clean photos": "Clean",
    "limpiar galería": "Clean",
    "fotos": "Photos",
}
_NAMES = {**{name.casefold(): name for name in CENTERS}, **_ALIASES}


def canonical_label(label):
    return _NAMES.get(label.strip().casefold()) if isinstance(label, str) else None


def dark_tiles(image):
    """Find full, square iOS tile backgrounds, excluding labels and individual glyphs."""
    height, width = image.shape[:2]
    # A bounded working size suffices for a phone grid even on a Retina screenshot.
    scale = min(1.0, 650 / width)
    if scale < 1:
        image = cv2.resize(
            image,
            (round(width * scale), round(height * scale)),
            interpolation=cv2.INTER_AREA,
        )
    height, width = image.shape[:2]
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    # Calibrated camera views can carry thin colored annotation lines across tiles.
    threshold, _ = cv2.threshold(gray, 0, 255, cv2.THRESH_OTSU)
    mask = (gray < min(105, threshold)).astype(np.uint8)
    k = max(3, round(width * 0.007)) | 1
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    _, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    return [
        (x / width, y / height, (x + w) / width, (y + h) / height)
        for x, y, w, h, area in stats[1:]
        if 0.115 < w / width < 0.196
        and 0.055 < h / height < 0.095
        and 0.65 < w / h < 1.50
        and area > 0.31 * w * h
    ]


def nearby_tile(boxes, expected):
    x, y = expected
    hits = [
        box
        for box in boxes
        if (center := center_of(box)) is not None
        and abs(center[0] - x) < 0.045
        and abs(center[1] - y) < 0.027
    ]
    return hits[0] if len(hits) == 1 else None


def _glyph_pixels(image, box):
    height, width = image.shape[:2]
    left, top, right, bottom = box
    inset_x, inset_y = (right - left) * 0.11, (bottom - top) * 0.11
    area = image[
        round((top + inset_y) * height) : round((bottom - inset_y) * height),
        round((left + inset_x) * width) : round((right - inset_x) * width),
    ]
    if not area.size:
        return np.empty(0, np.uint8), 0
    h, s, v = cv2.split(cv2.cvtColor(area, cv2.COLOR_BGR2HSV))
    return h[(s >= 42) & (v >= 53)], h.size


def glyph_hue(image, box, name):
    """Median tinted glyph hue, unwrapped around the known iOS color."""
    if name not in _HUES:
        return None
    hues, size = _glyph_pixels(image, box)
    if not size or len(hues) < size * 0.035:
        return None
    lo, hi = _HUES[name]
    center = (lo + ((hi - lo) % 180) / 2) % 180
    deltas = (hues.astype(float) - center + 90) % 180 - 90
    return round(center + np.median(deltas)) % 180


def glyph_color_matches(image, box, name, optical_hue=None):
    """A pink profile and pink search still require their own caption and column."""
    if name not in _HUES:
        return True
    hues, size = _glyph_pixels(image, box)
    if not size or not len(hues):
        return False
    lo, hi = _HUES[name]
    if optical_hue is not None:
        # Tight local color evidence measured on this camera; keep the tile
        # caption check for the two optically similar dark Shortcuts glyphs.
        lo, hi = (optical_hue - 4) % 180, (optical_hue + 4) % 180
    hue = (hues >= lo) & (hues <= hi) if lo < hi else (hues >= lo) | (hues <= hi)
    matched = hue.sum()
    return matched >= 0.035 * size and matched >= 0.50 * len(hues)


@dataclass(frozen=True)
class ShortcutPage:
    targets: dict

    def icon_box(self, view, label):
        return self.targets.get(canonical_label(label))


def _caption_runs():
    # OCR may join adjacent labels into one text box. Never identify an icon
    # based on its color alone or by splitting a merged caption at its midpoint.
    runs = {}
    for row in HOME_ROWS[:-1]:
        for start, name in enumerate(row):
            if not name:
                continue
            run = []
            for n in row[start:]:
                if n is None:
                    break
                run.append(n)
                runs["".join("".join(n.split()).casefold() for n in run)] = tuple(run)
    return runs


_RUNS = _caption_runs()
_MODAL = {
    "cancel",
    "cancelar",
    "ok",
    "edit",
    "editar",
    "done",
    "listo",
    "allow",
    "permitir",
}


def shortcut_page(view):
    """Corroborate labels across the current top row, Instagram row and lower grid."""
    named: set[str] = set()
    for r in view.ocr:
        key = "".join(r.label.casefold().split())
        if key in _MODAL:
            return None
        if r.conf < 0.75 or key not in _RUNS:
            continue
        run = _RUNS[key]
        left, top, right, bottom = r.bbox
        x0, y = CENTERS[run[0]]
        x1, _ = CENTERS[run[-1]]
        if (
            abs((top + bottom) / 2 - (y + 0.052)) > 0.025
            or not (left - 0.015 < x0 <= x1 < right + 0.015)
            or abs((left + right - x0 - x1) / 2) > 0.055
            or named.intersection(run)
        ):
            return None
        named.update(run)
    if not (
        {"SearchGram", "ProfileGram"} <= named
        and len(named.intersection(HOME_ROWS[0])) >= 2
        and named.intersection(("SearchTube", "SearchX"))
    ):
        return None
    image = cv2.imdecode(np.frombuffer(view.frame.data, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        return None
    boxes = dark_tiles(image)
    targets = {}
    for name in named:
        box = nearby_tile(boxes, CENTERS[name])
        if box and glyph_color_matches(image, box, name):
            targets[name] = box
    if not {"SearchGram", "ProfileGram"} <= targets.keys():
        return None
    return ShortcutPage(targets)
