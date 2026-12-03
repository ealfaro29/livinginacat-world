from types import SimpleNamespace as NS

import cv2
import numpy as np
import pytest

from entity.core.calibration import park_receipt
from entity.core.calibration.projection import fit_camera_projection, project_points
from entity.core.calibration.state import Calibration
from entity.core.calibration.transforms import ViewportShift
from entity.core.geometry import GRID_COLS_PCT, GRID_ROWS_PCT
from entity.core.vision.preprocess import (
    crop_to_phone_screen,
    rectify_camera_crop,
    rectify_camera_screen,
)


def measured(perspective=True):
    # The 15 physical calibration circles cover the viewport, offset from native Home.
    shift = ViewportShift(0, 141, 3, 1170, 2532)
    size = (700, 1100)
    viewport = (390, 797)
    grid = np.array(
        [
            shift.css_to_pct(x * viewport[0], y * viewport[1])
            for y in GRID_ROWS_PCT
            for x in GRID_COLS_PCT
        ]
    )
    model = np.array(
        [
            [0.74, 0.05, 0.09],
            [-0.025, 0.80, 0.11],
            [0.095 if perspective else 0.0, -0.06 if perspective else 0.0, 1],
        ]
    )
    pixels = np.round(project_points(model, grid) * size)
    optical = pixels / size
    affine, _ = cv2.estimateAffine2D(grid, optical)
    cal = Calibration(
        pct_to_cam=affine,
        cam_size=size,
        pct_to_grbl=np.array([[70.0, 0, -30], [0, -130, 65]]),
        screen_dimension={
            "width": 390,
            "height": 844,
            "viewport_width": viewport[0],
            "viewport_height": viewport[1],
        },
        viewport_shift=shift,
    )
    report = {
        "event": "camera.grid_fit",
        "affine": affine.tolist(),
        "screen_points": grid.tolist(),
        "camera_pixels": pixels.tolist(),
        "camera_normalized": optical.tolist(),
    }
    return cal, report, model


def test_recovered_projection_rectifies_native_corners_and_full_glass_gesture():
    cal, event, model = measured()
    assert cal.recover_camera_projection(event)
    active = Calibration.from_dict(cal.to_dict())
    transform = active.transforms()
    frame = np.full((1100, 700, 3), 32, np.uint8)
    # Mark the margins outside the 15-dot rectangle, the status bar, the heart, and the Home edge.
    controls = np.array(
        [
            [0.008, 0.008],
            [0.992, 0.008],
            [0.992, 0.992],
            [0.008, 0.992],
            [0.51, 0.027],
            [0.062, 0.853],
            [0.50, 0.984],
        ]
    )
    colors = [
        (255, 100, 0),
        (40, 220, 190),
        (255, 0, 140),
        (255, 255, 0),
        (220, 220, 220),
        (0, 0, 255),
        (180, 50, 80),
    ]
    for (x, y), pixel, color in zip(
        controls, project_points(model, controls) * cal.cam_size, colors, strict=True
    ):
        cv2.circle(frame, tuple(np.rint(pixel).astype(int)), 6, color, -1)
        assert np.linalg.norm(np.array(transform.pct_to_cam_pixel(x, y)) - pixel) < 3
        assert np.allclose(transform.pixel_to_pct(*pixel), (x, y), atol=0.004)
    # Native screen and feed can have different rasters. Normalized locations are identical.
    for cap, size in ((3000, (1170, 2532)), (900, (416, 900))):
        rect = rectify_camera_screen(frame, transform, active, max_long_edge=cap)
        assert rect.shape[1::-1] == size
        for p, color in zip(controls, colors, strict=True):
            x, y = np.rint(p * size).astype(int)
            assert np.max(np.abs(rect[y, x].astype(float) - color)) < 10
    # The arm still consumes the detected normalized center directly, in its own calibration.
    assert transform.pct_to_grbl_mm(*controls[-2]) == pytest.approx((-25.66, -45.89))
    reference = crop_to_phone_screen(frame, transform)
    previous = Calibration.from_dict(cal.to_dict() | {"camera_projection": None})
    assert np.array_equal(reference, crop_to_phone_screen(frame, previous.transforms()))
    archived = rectify_camera_crop(reference, transform, active, max_long_edge=900)
    x, y = np.rint(controls[-2] * [416, 900]).astype(int)
    assert tuple(archived[y, x]) == colors[-2]


@pytest.mark.parametrize(
    "change", ["affine", "pixels", "viewport", "evidence", "noisy", "plain"]
)
def test_archive_never_promotes_a_different_grid_or_unhelpful_perspective(change):
    cal, event, _ = measured(perspective=change != "plain")
    if change == "affine":
        event["affine"][0][0] += 0.00001
    elif change == "pixels":
        event["camera_pixels"][3][1] += 0.5
    elif change == "viewport":
        cal.screen_dimension["viewport_height"] -= 2
    elif change == "evidence":
        event["event"] = "camera.grid_detection"
    elif change == "noisy":
        event["camera_normalized"][5][0] += 0.09
        event["camera_pixels"][5][0] += 0.09 * cal.cam_size[0]
    assert not cal.recover_camera_projection(event)
    assert cal.camera_projection is None


def test_unmeasured_or_unbounded_transform_fails_closed():
    cal, event, _ = measured()
    camera = np.array(event["camera_normalized"])
    with pytest.raises(ValueError, match="Singular"):
        Calibration.from_dict(
            cal.to_dict() | {"camera_projection": [[1, 0, 0], [0, 1, 0], [-1, 0, 1]]}
        )
    assert (
        fit_camera_projection(np.zeros((15, 2)), camera, cal.cam_size, cal.pct_to_cam)
        is None
    )
    old = Calibration.from_dict(cal.to_dict())
    frame = np.zeros((1100, 700, 3), np.uint8)
    control = (0.20, 0.60)
    cv2.circle(
        frame, old.transforms().pct_to_cam_pixel(*control), 5, (255, 255, 255), -1
    )
    rect = rectify_camera_screen(frame, old.transforms(), old)
    h, w = rect.shape[:2]
    assert rect[round(control[1] * h), round(control[0] * w), 0] == 255


def test_absent_calibration_retains_diagnostic_frame_and_bounded_preview():
    frame = np.zeros((120, 80, 3), np.uint8)
    assert rectify_camera_screen(frame, None, NS()) is frame
    assert rectify_camera_screen(frame, None, NS(), max_long_edge=60).shape[:2] == (
        60,
        40,
    )


def test_measured_optics_preserves_the_existing_receipt_for_the_same_mechanical_setup():
    cal, event, _ = measured()
    proof = park_receipt.signature(cal, "controller")
    assert cal.recover_camera_projection(event)
    assert park_receipt.signature(cal, "controller") == proof
    assert park_receipt.signature(cal, "other port") != proof
    cal.pct_to_grbl[0, 2] += 1.25
    assert park_receipt.signature(cal, "controller") != proof
    cal.pct_to_grbl[0, 2] -= 1.25
    cal.pct_to_cam[1, 2] += 0.01
    assert park_receipt.signature(cal, "controller") != proof
