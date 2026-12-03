import json

import cv2
import numpy as np
import pytest

from entity.common.bbox import center_of
from entity.entity import shortcut_memory as memory


def geometry(directory, affine=None):
    bundle = {
        "screen_dimension": {"width": 320, "height": 693},
        "cam_size": [500, 1082],
        "pct_to_cam": affine or [[1, 0, 0], [0, 1, 0]],
    }
    (directory / "bundle.json").write_text(json.dumps(bundle), encoding="utf-8")


@pytest.fixture
def page(tmp_path):
    directory = tmp_path / "phone-1" / "calibration"
    directory.mkdir(parents=True)
    geometry(directory)
    from board_phone import shortcut_grid_image

    image, grid = shortcut_grid_image()
    return directory, image, {name: (x, y) for name, x, y, hue in grid}


def test_fourteen_native_icons_use_logical_glass_coordinates_and_distinct_dock(page):
    directory, image, slots = page
    memory.enroll_native_shortcut_memory(directory, image, camera_frame=image)
    path = directory / "home-views" / "shortcuts-home.v2.json"
    assert path.stat().st_mode & 0o777 == 0o600
    loaded = memory.load_shortcut_memory(directory)
    assert loaded.matches(image)
    for name, point in slots.items():
        assert center_of(loaded.icon_box(name)) == pytest.approx(point, abs=0.0021)
    assert loaded.icon_box("Instagram") == loaded.icon_box("ProfileGram")
    assert loaded.icon_box("Instagram Dock") != loaded.icon_box("ProfileGram")
    assert loaded.icon_box("Post screenshot") == loaded.icon_box("SS Upload")
    assert loaded.icon_box("Portapapeles") == loaded.icon_box("Clipboard")
    assert loaded.icon_box("Other") is None
    geometry(directory, [[0.8, 0, 0.07], [0, 0.8, 0.09]])
    refreshed = memory.load_shortcut_memory(directory)
    assert refreshed.matches(cv2.resize(image, (400, 865)))
    assert refreshed.icon_box("Instagram") == loaded.icon_box("Instagram")


def test_unverified_screenshot_or_unrelated_camera_never_replaces_layout(page):
    directory, image, slots = page
    memory.enroll_native_shortcut_memory(directory, image)
    path = directory / "home-views" / "shortcuts-home.v2.json"
    previous = path.read_bytes()
    for wrong in [image[:430], np.zeros_like(image)]:
        with pytest.raises(ValueError, match="missing|entire native"):
            memory.enroll_native_shortcut_memory(directory, wrong)
        with pytest.raises(ValueError, match="camera does not corroborate"):
            memory.enroll_native_shortcut_memory(directory, image, camera_frame=wrong)
    assert path.read_bytes() == previous


def test_reordered_grid_alerts_and_mismatched_frames_fall_back(page):
    directory, image, slots = page
    m = memory.enroll_native_shortcut_memory(directory, image)
    swap = image.copy()
    for a, b in [(0.154, 0.385), (0.385, 0.154)]:
        xa, xb = round(a * 500), round(b * 500)
        swap[70:205, xa - 48 : xa + 48] = image[70:205, xb - 48 : xb + 48]
    assert not m.matches(swap)
    for region in [((50, 88), (445, 164)), ((65, 255), (430, 440))]:
        modal = image.copy()
        cv2.rectangle(modal, *region, (42, 42, 42), -1)
        assert not m.matches(modal)
    assert not m.matches(image[:420])
    assert not m.matches(np.zeros_like(image))
    assert not m.matches(None)


def test_different_phone_or_logical_display_cannot_use_copied_memory(page):
    directory, image, slots = page
    memory.enroll_native_shortcut_memory(directory, image)
    orig = directory / "home-views" / "shortcuts-home.v2.json"
    other = directory.parent.parent / "phone-2" / "calibration"
    (other / "home-views").mkdir(parents=True)
    geometry(other)
    (other / "home-views" / orig.name).write_bytes(orig.read_bytes())
    assert memory.load_shortcut_memory(other) is None
    bundle = json.loads((directory / "bundle.json").read_text(encoding="utf-8"))
    bundle["screen_dimension"]["width"] = 390
    (directory / "bundle.json").write_text(json.dumps(bundle), encoding="utf-8")
    assert memory.load_shortcut_memory(directory) is None


def test_corrupt_or_incomplete_enrollment_stays_unavailable(page):
    directory, image, slots = page
    assert memory.load_shortcut_memory(directory) is None
    memory.enroll_native_shortcut_memory(directory, image)
    path = directory / "home-views" / "shortcuts-home.v2.json"
    original = path.read_bytes()
    for field, bad in [
        ("centers", list(slots)),
        ("centers", dict(slots, Instagram=slots["Safari"])),
        ("centers", dict(slots, Clipboard=[0.84, 0])),
        ("luma", "bogus!"),
        ("schema", "future"),
    ]:
        bundle = json.loads(original)
        bundle["layout"][field] = bad
        bundle["sha256"] = memory._digest(bundle["layout"])
        path.write_text(json.dumps(bundle), encoding="utf-8")
        assert memory.load_shortcut_memory(directory) is None
    path.write_bytes(original.replace(b'"SS Upload"', b'"SS upload"', 1))
    assert memory.load_shortcut_memory(directory) is None
    assert path.read_bytes() != original
    path.rename(path.with_name("shortcuts-page.v1.json"))
    assert memory.load_shortcut_memory(directory) is None


def test_unenrolled_phone_can_locate_clipboard_from_current_page_labels():
    from board_phone import shortcuts_page_view

    from entity.entity.home_shortcuts import shortcut_page
    from entity.entity.safari_navigation import observation

    view = observation(shortcuts_page_view())
    page = shortcut_page(view)
    assert center_of(page.icon_box(view, "Clipboard")) == pytest.approx(
        (0.154, 0.120), abs=0.012
    )
    hidden = observation(shortcuts_page_view(missing=("Clipboard",)))
    assert shortcut_page(hidden).icon_box(hidden, "Clipboard") is None


def test_optical_registration_tracks_camera_appearance_and_keeps_native_centers(page):
    directory, native, points = page
    height, width = native.shape[:2]

    def camera(frame):
        # A mounted camera sees the top row slightly higher and the tinted
        # shortcuts somewhat bluer than the screen pixels in the iOS screenshot.
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        hue = hsv[:, :, 0].astype(int)
        hue[hsv[:, :, 1] > 42] -= 16
        hsv[:, :, 0] = hue % 180
        image = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
        transform = np.float32([[1, 0.012, 1], [0.012, 1.005, -0.018 * height]])
        return cv2.warpAffine(
            image, transform, (width, height), borderMode=cv2.BORDER_REPLICATE
        )

    raw = camera(native)
    initial = memory.enroll_native_shortcut_memory(directory, native)
    native_path = directory / "home-views" / "shortcuts-home.v2.json"
    native_bytes = native_path.read_bytes()
    assert not initial.matches(raw)
    memory.enroll_native_shortcut_memory(directory, native, camera_frame=raw)
    assert native_path.read_bytes() == native_bytes
    learned = memory.load_shortcut_memory(directory)
    assert learned.points == initial.points and learned.matches(raw)
    assert learned.matches(cv2.GaussianBlur(raw, (3, 3), 0.4))

    # The only distinguishing evidence between the two dark system shortcuts
    # includes their captions and (now camera-specific) tint.
    swapped = native.copy()
    for a, b in ((0.154, 0.385), (0.385, 0.154)):
        xa, xb = round(a * width), round(b * width)
        swapped[75:207, xa - 49 : xa + 49] = native[75:207, xb - 49 : xb + 49]
    assert not learned.matches(camera(swapped))
    before = (directory / "home-views" / "shortcuts-home-optical.v2.json").read_bytes()
    with pytest.raises(ValueError, match="camera does not corroborate"):
        memory.enroll_native_shortcut_memory(
            directory, native, camera_frame=camera(swapped)
        )
    assert (
        directory / "home-views" / "shortcuts-home-optical.v2.json"
    ).read_bytes() == before
    assert not learned.matches(np.full_like(raw, 180))

    # A new optical transform invalidates only the image adjustment. The native
    # reference and its normalized tap coordinates remain available.
    geometry(directory, [[0.8, 0, 0.04], [0, 0.8, 0.09]])
    recalibrated = memory.load_shortcut_memory(directory)
    assert recalibrated.correction is None and recalibrated.points == initial.points
    assert recalibrated.matches(cv2.resize(native, (400, 865)))


def tint_glyphs(image, slots, deltas):
    """Vary only the colored pixels; keep positions, glyphs and captions intact."""
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    height, width = image.shape[:2]
    for name, delta in deltas.items():
        x, y = slots[name]
        cx, cy = round(x * width), round(y * height)
        tile = hsv[cy - 38 : cy + 38, cx - 38 : cx + 38]
        hue = tile[..., 0]
        tinted = tile[..., 1] >= 42
        hue[tinted] = (hue[tinted].astype(int) + delta) % 180
    return cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)


def test_refresh_optics_cross_checks_prior_hue_and_preserves_original_home(page):
    directory, native, slots = page
    previous = tint_glyphs(native, slots, {"Clipboard": -16, "SearchGram": -16})
    original = memory.enroll_native_shortcut_memory(directory, native, camera_frame=previous)
    layout = directory / "home-views" / "shortcuts-home.v2.json"
    optics = directory / "home-views" / "shortcuts-home-optical.v2.json"
    native_bytes, optical_bytes = layout.read_bytes(), optics.read_bytes()
    # Changing camera identity invalidates its old geometric registration.
    bundle = json.loads((directory / "bundle.json").read_bytes())
    bundle["cam_rotation"] = 2
    (directory / "bundle.json").write_text(json.dumps(bundle), encoding="utf-8")
    relocated = tint_glyphs(native, slots, {"Clipboard": -23, "SearchGram": -23})
    # Dark blue reflections in the black tile must not outvote its bright mark.
    x, y = slots["Alfonsito"]
    cx, cy = round(x * native.shape[1]), round(y * native.shape[0])
    region = relocated[cy-35:cy+35, cx-35:cx+35]
    region[region.max(axis=2) < 53] = (67, 39, 31)
    frames = [relocated.copy() for _ in range(3)]
    for index, frame in enumerate(frames):
        frame[2, 2] = 245 + index  # three separate captures of the same stationary scene
    old = memory.load_shortcut_memory(directory)
    assert old.correction is None and not old.matches(relocated)
    assert memory.enroll_optical_shortcut_memory(directory, native, frames, save=False).matches(relocated)
    assert layout.read_bytes() == native_bytes and optics.read_bytes() == optical_bytes
    refreshed = memory.enroll_optical_shortcut_memory(directory, native, frames)
    assert refreshed.points == original.points
    reloaded = memory.load_shortcut_memory(directory)
    assert reloaded.bright_glyphs and reloaded.matches(relocated)
    assert layout.read_bytes() == native_bytes
    wrong = tint_glyphs(relocated, slots, {"Clipboard": 16})
    assert not reloaded.matches(wrong)
    saved = optics.read_bytes()
    for unsupported, reason in ((frames[:1], "independently"), ([frames[0]]*3, "independently"),
                                ([*frames[:2], wrong], "disagree")):
        with pytest.raises(ValueError, match=reason):
            memory.enroll_optical_shortcut_memory(directory, native, unsupported)
    assert optics.read_bytes() == saved


def test_refresh_refuses_different_native_or_uncorroborated_color(page):
    directory, native, slots = page
    memory.enroll_native_shortcut_memory(directory, native, camera_frame=native)
    optics = directory / "home-views" / "shortcuts-home-optical.v2.json"
    original = optics.read_bytes()
    wrong = tint_glyphs(native, slots, {"Clipboard": -23})
    frames = [wrong.copy() for _ in range(3)]
    for index, frame in enumerate(frames):
        frame[2, 2] = 245 + index
    with pytest.raises(ValueError, match="icon color"):
        memory.enroll_optical_shortcut_memory(directory, native, frames)
    different = native.copy()
    cv2.circle(different, (220, 450), 4, (190, 190, 190), -1)
    with pytest.raises(ValueError, match="revision"):
        memory.enroll_optical_shortcut_memory(directory, different, [native.copy() for _ in range(3)])
    assert optics.read_bytes() == original


@pytest.mark.parametrize(
    "deltas",
    [
        (-7, -5, -6),  # observed after the carriage parked
        (-5, -2, -4),  # initial Home, smaller drift on ProfileGram
        (-10, -7, -4),  # additional resize / JPEG encoding
        (6, 5, 4),
    ],
)
def test_camera_warm_tints_may_drift_together_only(page, deltas):
    directory, image, slots = page
    learned = memory.enroll_native_shortcut_memory(directory, image, camera_frame=image)
    tinted = tint_glyphs(
        image,
        slots,
        dict(zip(("SearchGram", "ProfileGram", "SearchTube"), deltas, strict=True)),
    )
    assert learned.matches(tinted)
    assert learned.matches_structure(tinted)
    occluded = tinted.copy()
    cv2.rectangle(occluded, (40, 75), (218, 165), (45, 48, 54), -1)
    assert not learned.matches(occluded)
    assert not learned.matches_structure(occluded)


@pytest.mark.parametrize(
    "deltas",
    [
        {"SearchGram": -7},
        {"SearchGram": -7, "ProfileGram": -7},
        {"SearchGram": -7, "ProfileGram": 5, "SearchTube": -6},
        {"SearchGram": -14, "ProfileGram": -14, "SearchTube": -14},
        {"SearchGram": -7, "ProfileGram": -5, "SearchTube": -6, "SS Upload": 12},
    ],
)
def test_one_changed_glyph_or_unrelated_shortcut_color_is_rejected(page, deltas):
    directory, image, slots = page
    learned = memory.enroll_native_shortcut_memory(directory, image, camera_frame=image)
    assert not learned.matches(tint_glyphs(image, slots, deltas))
    # A separate OCR path can inspect geometrically intact images. Occlusions,
    # changed identities/captions and prompts never count as a structural match.
    assert learned.matches_structure(tint_glyphs(image, slots, deltas))
    changed = image.copy()
    h, w = image.shape[:2]
    x, y = slots["ProfileGram"]
    cx, cy = round(w * x), round(h * y)
    changed[cy + 41 : cy + 71, cx - 50 : cx + 50] = 215
    assert not learned.matches_structure(changed)
    covered = image.copy()
    cv2.rectangle(covered, (62, 260), (433, 430), (56, 56, 56), -1)
    assert not learned.matches_structure(covered)


@pytest.mark.parametrize(
    ("clip_shift", "upload_shift", "warm", "expected"),
    [
        (7, 2, (10, 7, 3), True),  # #163 under the new white balance
        (7, 0, (10, 7, 3), False),  # the adjacent system shortcut does not corroborate
        (7, 2, (10, 7, 0), False),  # two changing pinks alone are insufficient
        (7, 2, (11, 7, 3), False),
        (7, -2, (10, 7, 3), False),
        (13, 2, (10, 7, 3), False),
        (-2, 11, (10, 7, 3), False),  # the two actual system hues exchanged places
    ],
)
def test_bright_clipboard_keeps_its_identity_under_shared_drift(
    page, clip_shift, upload_shift, warm, expected
):
    from dataclasses import replace

    directory, image, slots = page
    learned = memory.enroll_native_shortcut_memory(directory, image, camera_frame=image)
    # Reproduce the two closely spaced camera hues stored on the mounted phone.
    baseline = tint_glyphs(
        image,
        slots,
        {
            n: target - learned.hues[n]
            for n, target in (("Clipboard", 109), ("SS Upload", 105))
        },
    )
    reference = memory._rectify(baseline, learned.mapping, learned.aspect)
    learned = replace(
        learned,
        bright_glyphs=True,
        reference=memory._luma(reference),
        hues={**learned.hues, "Clipboard": 109, "SS Upload": 105},
    )
    assert learned.matches(baseline)
    change = dict(zip(("SearchGram", "ProfileGram", "SearchTube"), warm, strict=True))
    drifted = tint_glyphs(
        baseline, slots, {**change, "Clipboard": clip_shift, "SS Upload": upload_shift}
    )
    assert learned.matches(drifted) is expected
    if expected:
        for n in ("Clipboard", "SS Upload"):
            cx, cy = slots[n]
            altered = drifted.copy()
            h, w = altered.shape[:2]
            cv2.rectangle(
                altered,
                (round(cx * w) - 45, round(cy * h) + 43),
                (round(cx * w) + 45, round(cy * h) + 65),
                (45, 48, 54),
                -1,
            )
            assert not learned.matches(altered)
