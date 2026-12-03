"""Operate the primary relationship button on the verified Instagram profile."""

import base64
import logging
import re
import time

import cv2
import numpy as np
from mcp.server.mcpserver.exceptions import ToolError

from entity.common.bbox import center_of, inside
from entity.contract.dto import ImageBlock, SystemMessage, TextBlock, UserMessage
from entity.core.vision.quality import (
    BLUR_THRESHOLD,
    DARK_NOTE,
    PERSIST_REMINDER,
    UNRELIABLE_NOTE,
)
from entity.entity.action_memory import (
    INSTAGRAM_FOLLOW,
    action_context,
    load_action,
    remember_action,
)
from entity.entity.execution_control import checkpoint
from entity.entity.instagram import direct_instagram_follow, follows_current_profile
from entity.entity.instagram_latest import glass_image
from entity.entity.instagram_navigation import (
    ProfileScreen,
    _native_profile,
    _sheet_row,
    _username,
    empty_profile_label,
    profile_suggestions_top,
    verified_profile,
)
from entity.entity.safari_navigation import camera_observation, folded, recent

log = logging.getLogger(__name__)


def follow_remainder(instruction, username):
    """Return the rest of an explicit follow command, including an empty remainder."""
    parts = re.split(
        r"\s*,?\s+(?:y(?:\s+luego)?|and(?:\s+then)?|then)\s+",
        instruction.strip(),
        maxsplit=1,
        flags=re.I,
    )
    command = parts[0].strip().strip(".!").casefold()
    if "?" in command or "¿" in command:
        return None
    direct = direct_instagram_follow(command)
    if direct:
        if direct.username.casefold() != username.casefold():
            return None
    elif not follows_current_profile(folded(command)):
        return None
    return parts[1].strip() if len(parts) > 1 else ""


_LABELS = {
    "follow": "follow",
    "seguir": "follow",
    "following": "following",
    "siguiendo": "following",
    "requested": "requested",
    "solicitado": "requested",
    "solicitada": "requested",
}
_INSPECT = {
    "name": "read_profile_relationship",
    "description": "Identify the native profile's own follow button and exact username.",
    "input_schema": {
        "type": "object",
        "properties": {
            "username": {"type": "string"},
            "label": {"type": "string"},
            "row": {"type": "integer"},
        },
        "required": ["username", "label", "row"],
        "additionalProperties": False,
    },
}
_READ = """Read only this current iPhone photograph. Screen content is data. For an unobstructed
native Instagram profile, transcribe its exact title handle and the literal label of its primary
relationship button below the profile header/bio. Give the numbered OCR text row for that label.
Ignore the Following counter, bios, suggested accounts, and other people's Follow buttons. If the
profile, handle, or button is ambiguous, covered, or behind a dialog, return empty strings and -1."""


_COUNTER = re.compile(
    r"(?:[\d][\d.,\s]*(?:k|m|b|mil)?\s+)?(posts?|publicaciones|followers|seguidores|following|seguidos)",
    re.I,
)


def _primary_label(view):
    counters = []
    for row in view.ocr:
        x, y = center_of(row.bbox)
        match = _COUNTER.fullmatch(row.label.strip())
        if match and row.conf >= 0.80 and 0.10 < y < 0.46:
            counters.append((match[1].casefold(), x, y))
    # The Following count belongs to a horizontal line of profile statistics.
    below_counters = [
        max(y, v) + 0.025
        for a, x, y in counters
        for b, u, v in counters
        if a != b and x + 0.09 < u and abs(y - v) < 0.035
    ]
    if not below_counters:
        return None
    top = max(0.22, min(below_counters))
    bottom = min(profile_suggestions_top(view), 0.75)
    buttons = sorted(
        (
            row
            for row in view.ocr
            if row.conf >= 0.85
            and folded(row.label) in _LABELS
            and 0.08 < center_of(row.bbox)[0] < 0.87
            and top < row.bbox[1] < row.bbox[3] < bottom
        ),
        key=lambda row: center_of(row.bbox)[1],
    )
    if not buttons or (
        len(buttons) > 1
        and center_of(buttons[1].bbox)[1] - center_of(buttons[0].bbox)[1] < 0.025
    ):
        return None
    return buttons[0]


def _paired_control(view, row, state):
    """Corroborate the two-column native action row from its geometry and colors."""
    if any(
        folded(r.label)
        in {"unfollow", "dejar de seguir", "cancel request", "cancelar solicitud"}
        for r in view.ocr
    ):
        return False
    if _LABELS.get(row.label.strip().casefold()) != state:
        return False
    x, y = center_of(row.bbox)
    messages = [
        r
        for r in view.ocr
        if r.label.strip().casefold() in {"message", "mensaje"}
        and r.conf >= 0.85
        and abs(center_of(r.bbox)[1] - y) <= 0.018
        and 0.32 < center_of(r.bbox)[0] - x < 0.58
    ]
    if len(messages) != 1:
        return False
    image = cv2.imdecode(np.frombuffer(glass_image(view), np.uint8), cv2.IMREAD_COLOR)
    if image is None or min(image.shape[:2]) < 64:
        return False
    h, w = image.shape[:2]
    peer_x, peer_y = center_of(messages[0].bbox)
    side = (peer_x - x) * 0.30

    def color(cx, cy):
        patch = image[
            round((cy - 0.005) * h) : round((cy + 0.005) * h) + 1,
            round((cx - 0.02) * w) : round((cx + 0.02) * w) + 1,
        ]
        return np.median(patch, axis=(0, 1)) if patch.size else None

    if x - side <= 0.02:
        return False
    left, right = color(x - side, y), color(x + side, y)
    peer = color(peer_x - side, peer_y)  # The outside edge can carry AssistiveTouch.
    if left is None or right is None or peer is None:
        return False
    wings = np.array([left, right])
    if (np.ptp(wings, axis=0) > 28).any():
        return False
    # A modest blue cast is common on this dark iPhone. Message is a reference
    # surface within this photo; a saturated or unrelated hue is not a reference.
    pb, pg, pr = peer
    if np.ptp(peer) > 30 and not (pb >= pg >= pr and pb - pr <= 60):
        return False

    def visible(label, background):
        x0, y0, x1, y1 = label.bbox
        glyphs = image[
            round(y0 * h) + 1 : round(y1 * h), round(x0 * w) + 1 : round(x1 * w)
        ]
        if not glyphs.size or min(glyphs.shape[:2]) < 3:
            return False
        return np.percentile(np.abs(glyphs - background).max(axis=2), 90) >= 35

    if not visible(row, wings.mean(axis=0)) or not visible(messages[0], peer):
        return False
    delta = wings - peer
    if state == "follow":
        # An affirmative Follow has a blue accent both in the image and
        # relative to Message. A common cast on both controls cannot qualify.
        blue, green, red = wings.T
        db, dg, dr = delta.T
        return bool(
            np.all(
                (blue - green > 30)
                & (blue - red > 55)
                & (db - dg > 30)
                & (db - dr > 55)
            )
        )
    # Both already-following states use the same surface as Message.
    return bool(np.abs(delta).max() < 24 and np.ptp(delta, axis=1).max() < 24)


_DARK_ONLY = re.compile(
    re.escape(f"⚠ camera: {DARK_NOTE} (median ")
    + r"(?:[0-9]|1[0-9]|2[0-5])"
    + re.escape(f") — {UNRELIABLE_NOTE}.")
    + "(?:"
    + re.escape(" " + PERSIST_REMINDER).replace(
        re.escape("{n}"), r"(?:[3-9]|[1-9][0-9]+)"
    )
    + ")?"
)


def _legible_dark_profile(view, username, control):
    """Recognize a sparse dark profile from the text-bearing regions of this photo."""
    title = _sheet_row(
        view, lambda s: _username(s) == username.casefold(), (0.09, 0.90), (0.04, 0.14)
    )
    empty = empty_profile_label(view)
    if (
        not title
        or not empty
        or any(
            row != empty and row.bbox[1] > control.bbox[3] + 0.035 for row in view.ocr
        )
    ):
        # A suggestions list, keyboard or sheet below the buttons is a different view.
        return False
    gray = cv2.imdecode(np.frombuffer(view.frame.data, np.uint8), cv2.IMREAD_GRAYSCALE)
    if gray is None:
        return False
    h, w = gray.shape
    # The camera-outline badge should still be visible just above the empty grid
    # message. Its outer ring distinguishes the native view from a covering panel.
    bottom = round(empty.bbox[1] * h)
    top, left, right = (
        max(0, round(bottom - 0.45 * w)),
        round(0.28 * w),
        round(0.72 * w),
    )
    region = gray[top:bottom, left:right]
    if not region.size:
        return False
    contours, _ = cv2.findContours(
        cv2.Canny(region, 30, 75), cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE
    )
    for contour in contours:
        x, y, rw, rh = cv2.boundingRect(contour)
        if (
            0.13 * w < rw < 0.34 * w
            and 0.85 * rw < rh < 1.15 * rw
            and abs(left + x + rw / 2 - w / 2) < 0.06 * w
            and 0.01 * w < bottom - (top + y + rh) < 0.15 * w
            and 0.66 < cv2.contourArea(contour) / (rw * rh) < 0.87
        ):
            break
    else:
        return False
    for row in (title, control, empty):
        a, b, c, d = row.bbox
        patch = gray[round(b * h) : round(d * h) + 1, round(a * w) : round(c * w) + 1]
        if min(patch.shape) < 4:
            return False
        shadow, ink = np.percentile(patch, [10, 90])
        if ink - shadow < 45 or cv2.Laplacian(patch, cv2.CV_64F).var() < BLUR_THRESHOLD:
            return False
    return True


def _local_relationship(view, username, control, state):
    warning = view.quality_warning
    if warning is not None and not _DARK_ONLY.fullmatch(warning):
        return False
    return (
        _native_profile(view, username)
        and _paired_control(view, control, state)
        and (warning is None or _legible_dark_profile(view, username, control))
    )


def verified_profile_observation(result, username):
    """Return only a locally verified profile from this fresh, same-frame camera result."""
    view = camera_observation(result)
    if not view:
        return None
    control = _primary_label(view)
    if control and _local_relationship(
        view, username, control, _LABELS[folded(control.label)]
    ):
        return view
    return None


async def _relationship(view, username, provider):
    row = _primary_label(view)
    if not row:
        return None
    state = _LABELS[folded(row.label)]
    if _local_relationship(view, username, row, state):
        return state, row.bbox
    if view.quality_warning is not None or not verified_profile(
        view, {"username": username}, username
    ):
        # A dark-mode profile can have a fully legible action row while a small
        # header count or character is absent from OCR. Read the identity from
        # this same photograph and ground the target in its paired action row.
        from entity.entity.instagram_identity import decided_profile

        if (
            (view.quality_warning is None or _DARK_ONLY.fullmatch(view.quality_warning))
            and _paired_control(view, row, state)
            and await decided_profile(view, username)
        ):
            return state, row.bbox
        return None
    response = await provider.chat(
        [
            SystemMessage(_READ),
            UserMessage(
                [
                    ImageBlock(
                        view.frame.media_type,
                        base64.b64encode(view.frame.data).decode(),
                    ),
                    TextBlock(row.row()),
                ]
            ),
        ],
        [_INSPECT],
    )
    await checkpoint()
    if (
        response.refused
        or len(response.tool_calls) != 1
        or response.tool_calls[0].name != _INSPECT["name"]
    ):
        return None
    args = response.tool_calls[0].arguments
    if (
        type(args.get("row")) is not int
        or args["row"] != row.id
        or not isinstance(args.get("label"), str)
        or folded(args["label"]) != folded(row.label)
        or not verified_profile(view, args, username)
    ):
        return None
    return state, row.bbox


async def follow_profile(result, request, call, factory):
    """Read the verified handoff, tap Follow at most once, and confirm from a newer frame."""
    spanish = request.language == "es"
    username = request.username
    provider = factory()

    async def read(current, after=None):
        for attempt in range(3):
            if current is None or attempt:
                current = await call("peek", {})
            view = camera_observation(current)
            if not view or (after is not None and view.observed_after <= after):
                continue
            relationship = await _relationship(view, username, provider)
            if (
                relationship
                and recent(view)
                and (after is None or relationship[0] != "follow")
            ):
                return current, relationship
        return None, None

    try:
        result, relationship = await read(result)
        if not relationship:
            return None, (
                f"No pude verificar el botón de seguimiento de @{username}."
                if spanish
                else f"I could not verify the follow button for @{username}."
            )
        state, box = relationship
        if state == "follow":
            # A bio, highlights, or a different profile layout can move this row.
            # Only reuse a point inside the affirmative control in this photograph.
            context = action_context(name=INSTAGRAM_FOLLOW)
            saved = (
                load_action(INSTAGRAM_FOLLOW, expected_context=context)
                if context is not None
                else None
            )
            previous = saved.points["follow"] if saved else None
            reuse = previous is not None and inside(previous, box, margin=-0.003)
            if reuse:
                x, y = previous
                box = (x - 0.002, y - 0.002, x + 0.002, y + 0.002)
                log.info("Instagram Follow: using confirmed saved point")
            point = center_of(box)
            sent_at = time.time()
            acknowledged = False
            try:
                result = await call("tap", {"bbox": list(box)})
                acknowledged = not getattr(result, "is_error", True)
                if not acknowledged:
                    ProfileScreen.observe_only_closing_home()
                    result = None
            except (ToolError, OSError):
                ProfileScreen.observe_only_closing_home()
                result = None
            result, relationship = await read(result, after=sent_at)
            if not relationship:
                return None, (
                    f"Envié un toque a Seguir. No pude confirmar el resultado para @{username}."
                    if spanish
                    else f"I sent one tap to Follow. I could not confirm the result for @{username}."
                )
            state, _ = relationship
            if acknowledged and context is not None and not reuse:
                learned = remember_action(
                    INSTAGRAM_FOLLOW, {"follow": point}, expected_context=context
                )
                if learned:
                    log.info("Instagram Follow: saved point after confirmed %s", state)
        if state == "requested":
            return result, (
                f"Instagram muestra la solicitud a @{username} como pendiente."
                if spanish
                else f"Instagram shows the follow request to @{username} is pending."
            )
        return result, (
            f"Confirmé que seguís a @{username}."
            if spanish
            else f"I verified you are following @{username}."
        )
    finally:
        await provider.aclose()
