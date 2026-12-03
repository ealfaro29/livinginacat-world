import cv2
import numpy as np
import pytest

from entity.entity.home_vision import (
    matches_app_reference,
    matches_home,
    matches_moving_app,
)


@pytest.fixture
def home():
    # Synthetic wallpaper, app grid and Dock without private phone captures.
    image = np.full((640, 320, 3), (62, 40, 24), np.uint8)
    rng = np.random.default_rng(412)
    for y in (64, 160, 256, 352, 547):
        for x in (20, 98, 176, 254):
            color = tuple(map(int, rng.integers(55, 235, 3)))
            cv2.rectangle(image, (x, y), (x + 47, y + 47), color, -1)
            cv2.circle(image, (x + 24, y + 24), 8, (234, 235, 232), 3)
    return image


def test_tolerates_camera_jitter_and_a_changed_clock(home):
    current = cv2.warpAffine(home, np.float32([[1, 0, 2], [0, 1, -3]]), (320, 640))
    current = cv2.convertScaleAbs(current, alpha=1.03, beta=6)
    cv2.putText(
        current, "11:25", (10, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255)
    )
    assert matches_home(current, home)


@pytest.mark.parametrize(
    "overlay", [(60, 240, 240, 360), (180, 430, 300, 495), (0, 492, 319, 638)]
)
def test_rejects_dialog_context_menu_and_changed_dock(home, overlay):
    current = home.copy()
    x0, y0, x1, y1 = overlay
    cv2.rectangle(current, (x0, y0), (x1, y1), (170, 174, 180), -1)
    assert not matches_home(current, home)


def test_rejects_app_switcher_with_wallpaper_and_home_card(home):
    current = cv2.GaussianBlur(home, (25, 25), 0)
    current[68:548, 40:280] = cv2.resize(home, (240, 480))
    assert not matches_home(current, home)


def test_rejects_unreadable_blur(home):
    assert not matches_home(cv2.GaussianBlur(home, (35, 35), 0), home)


def test_rejects_flat_or_incompatible_reference(home):
    blank = np.full_like(home, 100)
    assert not matches_home(blank, blank)
    assert not matches_home(home, home.transpose(1, 0, 2))
    assert not matches_home(None, home)
    assert not matches_home(home, None)


def test_app_reference_needs_distinct_content_but_no_dock(home):
    page = home.copy()
    page[:130] = (25, 25, 25)
    page[480:] = (36, 38, 34)
    reference = cv2.resize(page, (160, 320), interpolation=cv2.INTER_AREA)
    assert matches_app_reference(page, reference)
    assert not matches_home(page, reference)
    cv2.rectangle(page, (96, 230), (260, 355), (154, 140, 137), -1)
    assert not matches_app_reference(page, reference)


@pytest.fixture
def player(home):
    # Keep independent, visible navigation controls around a moving film.
    base = home.copy()
    for y in (26, 593):
        for x in (22, 87, 198, 270):
            cv2.circle(base, (x, y), 13, (250, 232, 224), 3)
    frames = []
    for offset in (16, 52, 83, 117, 145):
        frame = base.copy()
        cv2.circle(frame, (offset, 277), 16, (203, 76, 239), -1)
        frames.append(frame)
    return frames


def test_moving_app_matches_unseen_phase(player):
    assert matches_moving_app(player[-1], player[:-1])


@pytest.mark.parametrize("change", ["dialog", "corner", "blur", "different"])
def test_moving_app_rejects_changes_outside_enrolled_motion(player, change):
    frame = player[-1].copy()
    if change == "dialog":
        cv2.rectangle(frame, (87, 237), (239, 361), (32, 28, 145), -1)
    elif change == "corner":
        cv2.line(frame, (51, 2), (292, 573), (18, 18, 18), 58)
    elif change == "blur":
        frame = cv2.GaussianBlur(frame, (45, 45), 0)
    else:
        frame = cv2.flip(frame, 0)
    assert not matches_moving_app(frame, player[:-1])


def test_moving_app_rejects_incompatible_or_unstable_enrollment(player):
    assert not matches_moving_app(player[-1], player[:2])
    assert not matches_moving_app(
        player[-1], [*player[:2], player[0].transpose(1, 0, 2)]
    )
    inconsistent = player[0].copy()
    cv2.rectangle(inconsistent, (55, 90), (259, 520), (226, 224, 37), -1)
    assert not matches_moving_app(player[-1], [*player[:-1], inconsistent])
