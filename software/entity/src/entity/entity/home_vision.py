"""Confirm operator-verified iPhone pages from calibrated camera crops.

The reference is private to the phone and its current layout. A mismatch is
inconclusive: a different Home page, app, overlay or unreadable frame can all
produce it. Callers must resolve that ambiguity before selecting a gesture.
"""

from collections.abc import Sequence
from typing import TypeGuard

import cv2
import numpy as np

# Both crops span the same calibrated glass. Ignore the changing status bar.
# A small, fixed working image makes this check independent of detector models.
_SIZE = (160, 320)
_TOP = 20
_MARGIN = 3


def _screen(frame: np.ndarray) -> np.ndarray:
    small = cv2.resize(frame, _SIZE, interpolation=cv2.INTER_AREA)
    return cv2.GaussianBlur(small[_TOP:], (3, 3), 0)


def _valid_crop(image: object) -> TypeGuard[np.ndarray]:
    return (
        isinstance(image, np.ndarray)
        and image.ndim == 3
        and image.dtype == np.uint8
        and image.shape[2] == 3
        and min(image.shape[:2]) >= 64
    )


def _same_aspect(frame: np.ndarray, reference: np.ndarray) -> bool:
    h, w = frame.shape[:2]
    ref_h, ref_w = reference.shape[:2]
    return abs((w * ref_h) / (h * ref_w) - 1) <= 0.03


def _same_detail(expected: np.ndarray, current: np.ndarray, threshold: float) -> bool:
    before = cv2.cvtColor(expected, cv2.COLOR_BGR2GRAY)
    after = cv2.cvtColor(current, cv2.COLOR_BGR2GRAY)
    # A defocused screen retains the wallpaper colors when labels and
    # controls are no longer readable.
    return bool(
        before.std() >= 9
        and cv2.Laplacian(after, cv2.CV_32F).std()
        >= 0.45 * cv2.Laplacian(before, cv2.CV_32F).std()
        and cv2.matchTemplate(after, before, cv2.TM_CCOEFF_NORMED).item() >= threshold
    )


def matches_home(frame: np.ndarray | None, reference: np.ndarray | None) -> bool:
    """Confirm that both the app grid and the Dock match the verified Home page."""
    return _matches_reference(frame, reference, ((0, 0.50), (0.84, 1)))


def matches_app_reference(
    frame: np.ndarray | None, reference: np.ndarray | None
) -> bool:
    """Confirm the same static in-app page by its full appearance and its center."""
    return _matches_reference(frame, reference, ((0.22, 0.78),))


def _matches_reference(
    frame: np.ndarray | None,
    reference: np.ndarray | None,
    bands: tuple[tuple[float, float], ...],
) -> bool:
    if (
        not _valid_crop(frame)
        or not _valid_crop(reference)
        or not _same_aspect(frame, reference)
    ):
        return False

    current = _screen(frame)
    expected = _screen(reference)[_MARGIN:-_MARGIN, _MARGIN:-_MARGIN]
    height, width = expected.shape[:2]
    best = cv2.matchTemplate(current, expected, cv2.TM_CCOEFF_NORMED)
    _, similarity, _, (x, y) = cv2.minMaxLoc(best)
    if similarity < 0.91:
        return False
    current = current[y : y + height, x : x + width]

    # Each distinguishing band must contain visible detail and match locally.
    # A wallpaper alone or two matching, blank crops provide no evidence.
    for top, bottom in bands:
        band = slice(int(height * top), int(height * bottom))
        if not _same_detail(expected[band], current[band], 0.90):
            return False

    # A menu can cover only a few icons and still leave the global and Dock
    # scores high. Reject local regions with a concentration of changed pixels.
    # Allow a bounded exposure shift, while retaining dimming from a modal.
    drift = np.clip(cv2.mean(current)[:3] - np.array(cv2.mean(expected)[:3]), -12, 12)
    delta = current.astype(np.int16) - expected - np.rint(drift).astype(np.int16)
    changed = (np.abs(delta).max(axis=2) > 35).astype(np.float32)
    local = cv2.boxFilter(changed, -1, (22, 22), borderType=cv2.BORDER_REPLICATE)
    return local.max().item() < 0.50


def matches_moving_app(
    frame: np.ndarray | None, references: Sequence[np.ndarray]
) -> bool:
    """Confirm an enrolled moving page with stable upper and lower controls.

    Each small group is one human-verified view with one parking position.
    Require stable scene pixels throughout the center as well as four control
    regions. A video that changes everywhere cannot use this fast path.
    """
    if not _valid_crop(frame) or not 3 <= len(references) <= 8:
        return False
    if any(not _valid_crop(ref) or not _same_aspect(frame, ref) for ref in references):
        return False

    def thumbnail(image):
        small = cv2.resize(image, (120, 250), interpolation=cv2.INTER_AREA)
        # Keep the app's navigation bar below the iOS status strip.
        return cv2.GaussianBlur(small, (3, 3), 0)[6:-3, 3:-3]

    samples = np.stack([thumbnail(ref) for ref in references])
    expected = np.median(samples, axis=0).astype(np.uint8)
    current = thumbnail(frame)
    height, width = current.shape[:2]
    for top, bottom in ((0, 0.065), (0.89, 0.96)):
        for left, right in ((0, 0.45), (0.55, 1)):
            region = np.s_[
                int(top * height) : int(bottom * height),
                int(left * width) : int(right * width),
            ]
            if not _same_detail(expected[region], current[region], 0.92):
                return False

    # Learn variation from the enrolled frames only. The candidate must
    # never expand the mask by displaying a dialog or a different app.
    stable = np.ptp(samples, axis=0).max(axis=2) <= 34
    neighborhood = (29, 29)
    support = cv2.blur(stable.astype(np.float32), neighborhood)
    if stable.mean() < 0.60 or support.min() < 0.20:
        return False

    delta = np.abs(current.astype(np.int16) - expected).max(axis=2)
    mismatch = stable & (delta > 35)
    # A moving line or timestamp may briefly cross otherwise stable pixels.
    # A coherent patch of new content or broad dimming is an unknown screen.
    if np.count_nonzero(mismatch) > 0.10 * np.count_nonzero(stable):
        return False
    mask = mismatch.astype(np.float32)
    local = cv2.blur(mask, neighborhood)
    return bool(
        np.all(local < 0.55 * support) and cv2.blur(mask, (15, 15)).max() < 0.70
    )
