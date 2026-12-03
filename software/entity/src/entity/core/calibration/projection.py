"""Fit and validate the optical projection of a flat iPhone screen into the rotated camera."""

import cv2
import numpy as np


def project_points(matrix, points):
    points = np.asarray(points, dtype=np.float64)
    homogeneous = np.c_[points, np.ones(len(points))] @ matrix.T
    if homogeneous.shape[1] == 2:
        return homogeneous
    return homogeneous[:, :2] / homogeneous[:, 2:]


def validate_projection(matrix, affine):
    """A finite map across the whole glass, consistent with this camera's coarse affine."""
    matrix = np.asarray(matrix, dtype=np.float64)
    if (
        matrix.shape != (3, 3)
        or not np.isfinite(matrix).all()
        or abs(matrix[2, 2]) < 1e-9
    ):
        raise ValueError("Invalid screen-to-camera projection")
    matrix = matrix / matrix[2, 2]
    corners = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=float)
    denominators = np.c_[corners, np.ones(4)] @ matrix[2]
    if denominators.min() <= 0.2 or np.linalg.cond(matrix) > 1e6:
        raise ValueError("Singular screen-to-camera projection")
    if affine is None:
        raise ValueError("Missing companion camera affine")
    diff = project_points(matrix, corners) - project_points(affine, corners)
    glass_error = np.linalg.solve(affine[:, :2], diff.T)
    if np.linalg.norm(glass_error, axis=0).max() > 0.12:
        raise ValueError(
            "Screen-to-camera projection disagrees with the measured glass"
        )
    return matrix


def fit_camera_projection(screen, camera, camera_size, affine):
    """Accept perspective only when it predicts held-out measured dots better than the affine."""
    screen = np.asarray(screen, dtype=np.float64)
    camera = np.asarray(camera, dtype=np.float64)
    size = np.asarray(camera_size, dtype=np.float64)
    if (
        screen.shape != (15, 2)
        or camera.shape != screen.shape
        or not np.isfinite(screen).all()
        or not np.isfinite(camera).all()
        or np.min(screen) < 0
        or np.max(screen) > 1
        or np.min(camera) < 0
        or np.max(camera) > 1
        or np.unique(screen, axis=0).shape != screen.shape
        or np.min(np.ptp(screen, axis=0)) < 0.3
    ):
        return None
    matrix, _ = cv2.findHomography(screen, camera, 0)
    if matrix is None:
        return None
    try:
        matrix = validate_projection(matrix, affine)
    except (ValueError, np.linalg.LinAlgError):
        return None
    # Each prediction is on a dot that was not used to estimate that fit.
    # The comparison in sensor pixels accounts for the non-square frame.
    affine_errors = []
    projective_errors = []
    for i in range(len(screen)):
        keep = np.arange(len(screen)) != i
        h, _ = cv2.findHomography(screen[keep], camera[keep], 0)
        if h is None:
            return None
        a, _, rank, _ = np.linalg.lstsq(
            np.c_[screen[keep], np.ones(keep.sum())], camera[keep], rcond=None
        )
        if rank != 3:
            return None
        actual = camera[i]
        for model, errors in ((a.T, affine_errors), (h, projective_errors)):
            predicted = project_points(model, screen[i : i + 1])[0]
            errors.append(np.linalg.norm((predicted - actual) * size))
    affine_rms = np.sqrt(np.mean(np.square(affine_errors)))
    projective_rms = np.sqrt(np.mean(np.square(projective_errors)))
    if (
        not np.isfinite(projective_errors).all()
        or max(projective_errors) >= min(max(affine_errors), 0.01 * size.min())
        or affine_rms - projective_rms < 0.25
        or projective_rms >= 0.9 * affine_rms
    ):
        return None
    return matrix
