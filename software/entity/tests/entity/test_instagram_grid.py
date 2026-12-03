import cv2
import numpy as np
import pytest

from entity.entity.instagram_grid import first_grid_rows


def profile(*, top=480, height=900, selected=0, glyph=True, neighbors=True):
    canvas = np.full((height, 416, 3), 14, np.uint8)
    for i, x in enumerate((52, 156, 260, 364)):
        if i == 0 and glyph:
            for dx in (-7, 0, 7):
                for dy in (-8, 0, 8):
                    cv2.rectangle(
                        canvas,
                        (x + dx - 2, top - 26 + dy),
                        (x + dx + 2, top - 21 + dy),
                        (220,) * 3,
                        -1,
                    )
        if i and neighbors:
            cv2.circle(canvas, (x, top - 24), 11, (132,) * 3, 2)
        if i == selected:
            cv2.rectangle(canvas, (x - 33, top - 3), (x + 33, top - 1), (224,) * 3, -1)
    rng = np.random.default_rng(46)
    for row in range(2):
        for col in range(3):
            x, right = (round(c * 416 / 3) for c in (col, col + 1))
            y, bottom = top + row * 185, min(height, top + (row + 1) * 185)
            if y >= height:
                continue
            base = (20, 94, 157)[col]
            patch = rng.integers(
                base, base + 90, (bottom - y, right - x, 3), dtype=np.uint8
            )
            canvas[y:bottom, x:right] = patch
    return canvas


@pytest.mark.parametrize("light", [False, True])
@pytest.mark.parametrize("width", [416, 832])
def test_first_two_complete_rows_on_rectified_glass(light, width):
    frame = profile()
    frame = 255 - frame if light else frame
    boxes = first_grid_rows(cv2.resize(frame, (width, round(width * 900 / 416))))
    assert len(boxes) == 6
    for index, (left, top, right, bottom) in enumerate(boxes):
        col, row = index % 3, index // 3
        assert (left, right) == pytest.approx((col / 3, (col + 1) / 3))
        assert (top, bottom) == pytest.approx(
            ((480 + row * 185) / 900, (665 + row * 185) / 900), abs=2 / 900
        )


def test_only_first_row_fits():
    assert len(first_grid_rows(profile(top=618))) == 3
    assert not first_grid_rows(profile(top=760))


@pytest.mark.parametrize(
    "settings", [{"selected": 1}, {"glyph": False}, {"neighbors": False}, {"top": 95}]
)
def test_requires_selected_posts_grid_and_visible_profile_header(settings):
    assert not first_grid_rows(profile(**settings))


def test_absent_poster_or_partial_overlay_does_not_produce_bogus_positions():
    empty = profile()
    empty[480:665, 280:] = 18
    assert not first_grid_rows(empty)
    obscured_second = profile()
    obscured_second[810:852] = 12
    assert len(first_grid_rows(obscured_second)) == 3


def test_normal_single_image_is_not_three_thumbnails():
    frame = profile()
    rng = np.random.default_rng(4)
    frame[480:] = rng.integers(5, 190, frame[480:].shape, dtype=np.uint8)
    assert not first_grid_rows(frame)


@pytest.mark.parametrize(
    "frame", [None, np.zeros((900, 416), np.uint8), np.zeros((100, 90, 3), np.uint8)]
)
def test_unsuitable_input(frame):
    assert not first_grid_rows(frame)
