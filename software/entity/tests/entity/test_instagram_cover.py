import cv2
import numpy as np
import pytest

from entity.entity.instagram_cover import same_cover


def artwork(seed):
    rng = np.random.default_rng(seed)
    image = np.full((540, 416, 3), 38, np.uint8)
    for index in range(90):
        x, y = rng.integers([0, 0], [416, 395]).tolist()
        color = rng.integers(0, 245, size=3).tolist()
        cv2.circle(image, (x, y), int(rng.integers(4, 35)), color, -1)
        cv2.putText(image, str(index), (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.42, color, 1)
    # Branding and a three-line caption shared by two otherwise different posts.
    for i, text in enumerate(["COMMON TITLE", "TEMPLATE", "BRAND NAME"]):
        cv2.putText(
            image,
            text,
            (14, 420 + 46 * i),
            cv2.FONT_HERSHEY_SIMPLEX,
            1.18,
            (240, 240, 240),
            2,
        )
    return image


def tile(image):
    cropped = image[6:531, 8:405]
    result = cv2.resize(cropped, (138, 184), interpolation=cv2.INTER_AREA)
    cv2.rectangle(result, (126, 4), (134, 12), (255, 255, 255), -1)
    return result


def post(image, *, inset=False):
    screen = np.full((900, 416, 3), 23, np.uint8)
    if inset:
        screen[270:486, 128:294] = cv2.resize(image, (166, 216))
    else:
        screen[156:696] = image
    cv2.putText(
        screen, "post author", (13, 128), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (220,) * 3, 2
    )
    cv2.putText(
        screen, "2 hours ago", (15, 848), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (180,) * 3, 1
    )
    return cv2.imencode(".jpg", screen, [cv2.IMWRITE_JPEG_QUALITY, 72])[1].tobytes()


def test_matches_media_across_jpeg_resizing_crops_and_thumbnail_badges():
    image = artwork(49)
    assert same_cover(tile(image), post(image), heart_top=0.825)


def test_shared_design_and_text_do_not_identify_the_post():
    assert not same_cover(tile(artwork(49)), post(artwork(82)), heart_top=0.825)


def test_small_inset_of_same_art_is_not_the_same_post():
    image = artwork(49)
    assert not same_cover(tile(image), post(image, inset=True), heart_top=0.825)


@pytest.mark.parametrize("heart_top", [0.0, 0.825, float("nan")])
def test_blank_or_invalid_cover_is_inconclusive(heart_top):
    image = np.full((540, 416, 3), 23, np.uint8)
    assert not same_cover(tile(image), post(image), heart_top=heart_top)
