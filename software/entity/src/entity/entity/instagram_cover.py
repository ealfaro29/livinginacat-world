"""Match a selected grid thumbnail to the media above a post's own Like button."""

from itertools import pairwise

import cv2
import numpy as np


def same_cover(
    thumbnail_bgr: np.ndarray, detail_jpeg: bytes, *, heart_top: float
) -> bool:
    """Require the same artwork across the media, even if Instagram crops its cover."""
    if (
        thumbnail_bgr is None
        or thumbnail_bgr.ndim != 3
        or thumbnail_bgr.shape[2] != 3
        or min(thumbnail_bgr.shape[:2]) < 42
        or thumbnail_bgr.dtype != np.uint8
        or not detail_jpeg
        or not 0.32 < heart_top < 0.96
    ):
        return False
    detail = cv2.imdecode(np.frombuffer(detail_jpeg, np.uint8), cv2.IMREAD_GRAYSCALE)
    if detail is None or min(detail.shape) < 150:
        return False
    height, width = detail.shape
    media = detail[round(height * 0.12) : round(height * (heart_top - 0.012))]
    detail = cv2.resize(media, (416, round(416 * media.shape[0] / width)))
    thumbnail = cv2.cvtColor(thumbnail_bgr, cv2.COLOR_BGR2GRAY)
    h, w = thumbnail.shape
    thumbnail = cv2.resize(thumbnail, (264, round(264 * h / w)))

    detector = cv2.SIFT.create(nfeatures=700, contrastThreshold=0.018)
    kp1, desc1 = detector.detectAndCompute(thumbnail, None)
    kp2, desc2 = detector.detectAndCompute(detail, None)
    if min(len(kp1), len(kp2)) < 16:
        return False
    pairs = cv2.BFMatcher().knnMatch(desc1, desc2, k=2)
    matches = [a for a, b in pairs if a.distance < 0.75 * b.distance]
    if len(matches) < 16:
        return False
    source = np.asarray([kp1[m.queryIdx].pt for m in matches], dtype=np.float32)
    target = np.asarray([kp2[m.trainIdx].pt for m in matches], dtype=np.float32)
    mapping, inliers = cv2.findHomography(source, target, cv2.RANSAC, 3.0)
    if mapping is None:
        return False
    supported = source[inliers.ravel().astype(bool)]
    th, tw = thumbnail.shape
    if len(supported) < max(16, len(matches) * 0.48):
        return False
    if cv2.contourArea(cv2.convexHull(supported)) < 0.16 * th * tw:
        return False
    corners = np.asarray([[[0, 0], [tw, 0], [tw, th], [0, th]]], dtype=np.float32)
    projected = cv2.perspectiveTransform(corners, mapping)[0] / detail.shape[::-1]
    if (
        not np.isfinite(projected).all()
        or (projected < -0.30).any()
        or (projected > 1.30).any()
    ):
        return False
    # Reject a copy printed in a small inset or a thumbnail in another grid.
    tl, tr, br, bl = projected
    if min(tr[0] - tl[0], br[0] - bl[0], bl[1] - tl[1], br[1] - tr[1]) < 0.50:
        return False

    # A logo or caption repeated on other posts can have dozens of identical
    # keypoints. Compare the aligned image across upper, middle and lower thirds.
    aligned = cv2.warpPerspective(
        detail, mapping, (tw, th), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
    )
    visibility = cv2.warpPerspective(
        np.full(detail.shape, 255, np.uint8),
        mapping,
        (tw, th),
        flags=cv2.INTER_NEAREST | cv2.WARP_INVERSE_MAP,
    )
    x = np.rint(np.linspace(0.06 * tw, 0.94 * tw, 4)).astype(int)
    y = np.rint(np.linspace(0.06 * th, 0.94 * th, 4)).astype(int)
    smooth_thumb = cv2.GaussianBlur(thumbnail, (5, 5), 0)
    smooth_detail = cv2.GaussianBlur(aligned, (5, 5), 0)
    total_agreements = 0
    for top, bottom in pairwise(y):
        agreements = 0
        for left, right in pairwise(x):
            rc = np.s_[top:bottom, left:right]
            a, b = smooth_thumb[rc], smooth_detail[rc]
            if np.mean(visibility[rc] > 0) < 0.95 or min(a.std(), b.std()) < 6:
                continue
            score = cv2.matchTemplate(a, b, cv2.TM_CCOEFF_NORMED).item()
            agreements += score >= 0.72
        if agreements == 0:
            return False
        total_agreements += agreements
    return total_agreements >= 6
