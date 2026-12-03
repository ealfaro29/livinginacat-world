"""Locate complete rows under the selected Instagram profile grid tab on the glass."""

import cv2
import numpy as np

_WIDTH = 416
_TILE_HEIGHT = _WIDTH * 4 / 9  # Three equal-width 3:4 thumbnails.
Box = tuple[float, float, float, float]


def _grid_icon(mask, center, line):
    """The selected posts tab is nine separate squares in three aligned rows."""
    left, top = center - 21, line - 42
    patch = mask[top : line - 6, left : center + 22]
    _, _, components, centers = cv2.connectedComponentsWithStats(patch)
    dots = [
        point
        for (_, _, width, height, area), point in zip(
            components[1:], centers[1:], strict=True
        )
        if 2 <= width <= 8
        and 3 <= height <= 10
        and area >= max(8, width * height * 0.6)
    ]
    if len(dots) != 9:
        return False
    dot_rows = np.asarray(sorted(dots, key=lambda p: p[1])).reshape(3, 3, 2)
    rows = np.asarray([row[np.argsort(row[:, 0])] for row in dot_rows])
    xs, ys = rows[:, :, 0], rows[:, :, 1]
    gaps = np.r_[np.diff(xs, axis=1).ravel(), np.diff(ys, axis=0).ravel()]
    return (
        np.all((gaps >= 4.5) & (gaps <= 12))
        and np.ptp(xs, axis=0).max() <= 2.5
        and np.ptp(ys, axis=1).max() <= 2.5
        and abs(left + xs[1, 1] - center) <= 3
        and 16 <= line - (top + ys[1, 1]) <= 31
    )


def _neighbor_tabs(gray, center, line):
    tabs = min((3, 4), key=lambda count: abs(_WIDTH / (2 * count) - center))
    if abs(_WIDTH / (2 * tabs) - center) > 5:
        return False
    count = 0
    for column in range(1, tabs):
        x = round(_WIDTH * (column + 0.5) / tabs)
        patch = gray[line - 39 : line - 5, x - 19 : x + 20].astype(np.int16)
        background = np.median(np.r_[patch[:, 0], patch[:, -1]])
        yy, xx = np.nonzero(np.abs(patch - background) > 26)
        if 28 <= len(xx) <= 470 and 10 <= np.ptp(xx) <= 31 and 10 <= np.ptp(yy) <= 31:
            count += 1
    return count >= 2


def _grid_top(gray):
    candidates = []
    height = len(gray)
    for polarity in (gray, 255 - gray):
        for level in (110, 150):
            mask = (polarity >= level).astype(np.uint8)
            lines = cv2.morphologyEx(
                mask[:, :134], cv2.MORPH_OPEN, np.ones((1, 39), np.uint8)
            )
            _, _, regions, _ = cv2.connectedComponentsWithStats(lines)
            for x, y, width, thickness, _ in regions[1:]:
                center = round(x + (width - 1) / 2)
                if (
                    46 <= width <= 109
                    and thickness <= 5
                    and 45 <= center <= 75
                    and 0.22 * height <= y < height - _TILE_HEIGHT
                    and _grid_icon(mask, center, y)
                    and _neighbor_tabs(gray, center, y)
                ):
                    candidates.append(int(y + thickness))
    if candidates and max(candidates) - min(candidates) <= 3:
        return round(float(np.median(candidates)))
    return None


def _has_thumbnails(row):
    # Require photographic variation through each third of all three posters.
    # Missing tiles, unloaded skeletons and solid overlays must not produce targets.
    for cell in np.array_split(row, 3, axis=1):
        inner = cell[:, 8:-8]
        for band in (*np.array_split(inner, 3), inner[-18:-2]):
            edges = np.abs(np.diff(band, axis=0)).max(axis=2)
            if (
                np.mean(edges > 12) < 0.025
                or np.percentile(band, 95) - np.percentile(band, 5) < 30
            ):
                return False
    # The adjoining edges of the posters must also differ at both column divisions.
    middle = row[5:-5]

    def across(x):
        left = middle[:, x - 3 : x].mean(axis=1)
        right = middle[:, x + 1 : x + 4].mean(axis=1)
        return np.abs(right - left).max(axis=1)

    visible_seam = False
    for boundary in (round(_WIDTH / 3), round(2 * _WIDTH / 3)):
        contrast = across(boundary)
        if np.mean(contrast > 15) < 0.16:
            return False
        nearby = (across(boundary - 7).mean() + across(boundary + 7).mean()) / 2
        if contrast.mean() > 1.25 * nearby + 1:
            visible_seam = True
    return visible_seam


def first_grid_rows(image_bgr: np.ndarray) -> tuple[Box, ...]:
    """Return three or six complete thumbnail boxes (x1, y1, x2, y2) in reading order."""
    if not isinstance(image_bgr, np.ndarray) or image_bgr.ndim != 3:
        return ()
    h, w, channels = image_bgr.shape
    if (
        channels != 3
        or image_bgr.dtype != np.uint8
        or w < 180
        or not 1.55 * w < h < 2.65 * w
    ):
        return ()
    height = round(h * _WIDTH / w)
    frame = cv2.resize(image_bgr, (_WIDTH, height), interpolation=cv2.INTER_AREA)
    top = _grid_top(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY))
    if top is None:
        return ()
    boxes: list[Box] = []
    for index in range(2):
        y1, y2 = (top + round((index + i) * _TILE_HEIGHT) for i in (0, 1))
        if y2 > height - 12 or not _has_thumbnails(frame[y1:y2].astype(np.int16)):
            break
        boxes.extend((c / 3, y1 / height, (c + 1) / 3, y2 / height) for c in range(3))
    return tuple(boxes)
