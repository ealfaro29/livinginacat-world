"""Leave a verified Instagram relationship using only the native account controls."""

import asyncio
import re
import time

import cv2
import numpy as np
from mcp.server.mcpserver.exceptions import ToolError

from entity.common import config
from entity.common.bbox import center_of
from entity.common.provider_errors import ProviderConfigurationError, ProviderError
from entity.contract.decision import (
    ActionCandidate,
    DecisionContext,
    DecisionElement,
    DecisionFrame,
    DecisionQuestion,
    DecisionRequest,
)
from entity.core.vision.quality import BLUR_THRESHOLD
from entity.entity.execution_control import checkpoint
from entity.entity.home_decision import HOME_MODEL, MIN_SCREEN_PROBABILITY
from entity.entity.instagram_follow import _DARK_ONLY, _relationship
from entity.entity.instagram_identity import decided_profile
from entity.entity.instagram_latest import glass_image
from entity.entity.instagram_navigation import ProfileScreen
from entity.entity.safari_navigation import camera_observation, folded, recent
from entity.provider.services.factory import make_decision_provider

_UNFOLLOW = {"unfollow", "dejar de seguir"}
# The mounted camera read the glared initial U as O on an otherwise grounded
# English menu. This single observed error may request a visual check, never a tap.
_MENU_OCR_CANDIDATE = "onfollow"
_CANCEL = {"cancel", "cancelar"}
# Native Following menu options, in either language. The actions are evidence
# for a relationship sheet; their boxes must never be used as tap targets.
_MENU_OPTIONS = {
    "mute",
    "silenciar",
    "restrict",
    "restringir",
    "add to favorites",
    "add to favourites",
    "agregar a favoritos",
    "anadir a favoritos",
    "add to close friends list",
    "add to close friends",
    "agregar a mejores amigos",
    "anadir a mejores amigos",
    "notifications",
    "notificaciones",
}


def _legible_sheet_rows(view, anchors):
    """Dark-mode sheets need text-bearing pixels inside all of the OCR anchors."""
    if not view.quality_warning:
        return True
    image = cv2.imdecode(np.frombuffer(glass_image(view), np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        return False
    height, width = image.shape[:2]
    if width < 170 or not 1.5 < height / width < 2.7:
        return False
    for row in anchors:
        a, b, c, d = row.bbox
        # Inset past a possible annotation outline. Choose the channel with the
        # clearest text: Instagram's red Unfollow glyphs are dim in grayscale.
        patch = image[
            round(b * height) + 2 : round(d * height) - 1,
            round(a * width) + 2 : round(c * width) - 1,
        ]
        if min(patch.shape[:2]) < 5:
            return False
        p10, p94 = np.percentile(patch, [10, 94], axis=(0, 1))
        contrast = p94 - p10
        best = int(contrast.argmax())
        if (
            contrast[best] < 35
            or cv2.Laplacian(patch[:, :, best], cv2.CV_64F).var() < BLUR_THRESHOLD
        ):
            return False
    return True


def _sheet_control(view, username):
    if view.quality_warning and not _DARK_ONLY.fullmatch(view.quality_warning):
        return None
    rows = [(row, folded(row.label), *center_of(row.bbox)) for row in view.ocr]
    if any(
        r[1]
        in {
            "report",
            "reportar",
            "denunciar",
            "block",
            "bloquear",
            "allow",
            "permitir",
            "not now",
            "ahora no",
        }
        for r in rows
    ):
        return None
    actions = [
        r
        for r in rows
        if r[0].label.strip().casefold() in _UNFOLLOW | {_MENU_OCR_CANDIDATE}
    ]
    if len(actions) != 1:
        return None
    row, _, x, y = actions[0]
    if row.conf < 0.90 or not 0.045 < x < 0.90 or not 0.34 < y < 0.95:
        return None
    needs_decision = row.label.strip().casefold() == _MENU_OCR_CANDIDATE
    name = username.casefold()
    headers = {
        r[0].label.strip().lower().removeprefix("@")
        for r in rows
        if r[0].conf >= 0.90
        and 0.14 < r[2] < 0.87
        and 0.06 < r[3] < 0.113
        and re.fullmatch(r"@?[a-zA-Z0-9._]{1,30}", r[0].label.strip())
    }
    if headers - {name}:
        return None
    question = re.compile(
        rf"(?:unfollow\s+@?{re.escape(name)}|(?:dejar de seguir|quieres dejar de seguir)"
        rf"\s+a\s+@?{re.escape(name)})\s*\?\Z"
    )
    # A private-account confirmation is a distinct screen. Require its own
    # question naming this exact account and a separate Cancel below the action.
    questions = [
        r
        for r in rows
        if r[0].conf >= 0.90
        and 0.18 < r[2] < 0.82
        and 0.20 < r[3] < y - 0.015
        and question.fullmatch(r[0].label.strip().casefold().lstrip("¿"))
    ]
    cancels = [r for r in rows if r[1] in _CANCEL]
    if cancels:
        if (
            not needs_decision
            and len(questions) == len(cancels) == 1
            and cancels[0][0].conf >= 0.90
            and abs(cancels[0][2] - x) < 0.12
            and y + 0.01 < cancels[0][3] < y + 0.20
            and _legible_sheet_rows(view, (questions[0][0], row, cancels[0][0]))
        ):
            return "confirm", row.bbox
        return None
    # The menu must name the account inside the sheet, not just in the native
    # profile bar behind it or as a mention in the bio. Check ordered peer rows
    # in that same panel, so one Unfollow label in user content is insufficient.
    titles = [
        r
        for r in rows
        if r[0].label.strip().casefold().removeprefix("@") == name
        and r[0].conf >= 0.90
        and 0.25 < r[2] < 0.75
        and 0.22 < r[3] < y - 0.06
    ]
    if len(titles) != 1:
        return None
    options = [
        r
        for r in rows
        if r[0].conf >= 0.88
        and r[1] in _MENU_OPTIONS
        and titles[0][3] + 0.012 < r[3] < y - 0.012
        and abs(r[0].bbox[0] - row.bbox[0]) < 0.14
    ]
    if (
        len({r[1] for r in options}) >= 2
        and max(r[3] for r in options) - min(r[3] for r in options) > 0.025
        and _legible_sheet_rows(view, (titles[0][0], row, *(r[0] for r in options)))
    ):
        if needs_decision:
            if y < 0.60 or any(r[0].conf >= 0.85 and r[3] > y + 0.012 for r in rows):
                return None
            return "menu_candidate", row.bbox
        return "menu", row.bbox
    return None


def _menu_evidence(view, username, box):
    """Create one read-only Decisions image from the captured sheet and its two labels."""
    titles = [
        r
        for r in view.ocr
        if r.label.strip().casefold().removeprefix("@") == username.casefold()
        and 0.25 < center_of(r.bbox)[0] < 0.75
        and 0.22 < center_of(r.bbox)[1] < box[1] - 0.04
    ]
    if len(titles) != 1:
        return None
    title = titles[0].bbox
    data = glass_image(view)
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        return None
    height, width = image.shape[:2]
    if width < 170 or not 1.5 < height / width < 2.7:
        return None
    # Upper panel: complete native sheet, without the dimmed profile behind it.
    top = max(0, round((title[1] - 0.075) * height))
    bottom = min(height, round((box[3] + 0.045) * height))
    output_w = 720
    sheet_h = round((bottom - top) * output_w / width)
    if sheet_h < 40:
        return None
    sheet = cv2.resize(
        image[top:bottom], (output_w, sheet_h), interpolation=cv2.INTER_CUBIC
    )
    # Lower panels are literal enlargements of the title and last label from the
    # same clean pixels. No OCR text or model-generated pixels are added.
    panel_w, panel_h, gap = 356, 128, 8
    output_h = sheet_h + gap + panel_h
    combined = np.full((output_h, output_w, 3), 24, dtype=np.uint8)
    combined[:sheet_h] = sheet

    def detail(bbox, panel_x):
        x0, y0, x1, y1 = (
            bbox[0] * width,
            bbox[1] * height,
            bbox[2] * width,
            bbox[3] * height,
        )
        left, right = max(0, int(x0) - 6), min(width, int(np.ceil(x1)) + 6)
        upper, lower = max(0, int(y0) - 4), min(height, int(np.ceil(y1)) + 4)
        if right <= left or lower <= upper:
            return None
        scale = min(panel_w / (right - left), panel_h / (lower - upper))
        w, h = round((right - left) * scale), round((lower - upper) * scale)
        crop = cv2.resize(
            image[upper:lower, left:right], (w, h), interpolation=cv2.INTER_CUBIC
        )
        x, y = panel_x + (panel_w - w) // 2, sheet_h + gap + (panel_h - h) // 2
        combined[y : y + h, x : x + w] = crop
        sx, sy = w / (right - left), h / (lower - upper)
        return (
            (x + (x0 - left) * sx) / output_w,
            (y + (y0 - upper) * sy) / output_h,
            (x + (x1 - left) * sx) / output_w,
            (y + (y1 - upper) * sy) / output_h,
        )

    if detail(title, 0) is None:
        return None
    target = detail(box, panel_w + gap)
    if target is None:
        return None
    ok, png = cv2.imencode(".png", combined)
    if not ok:
        return None
    return DecisionFrame(
        view.frame.id + "-menu", png.tobytes(), "image/png", output_w, output_h
    ), target


async def _decided_menu_target(view, username, box):
    """Authorize an OCR discrepancy only when the clean pixels prove owner and label."""
    if not config.CONFIG.decision.verify_instagram_profile or not recent(view):
        return False
    decision = None
    try:
        await checkpoint()
        if not recent(view):
            return False
        evidence = _menu_evidence(view, username, box)
        if evidence is None or not recent(view):
            return False
        frame, detail_box = evidence
        target_ref = f"{frame.id}:last_menu_row"
        context = DecisionContext(
            frame.id, frame=frame, ocr=(DecisionElement(target_ref, detail_box),)
        )
        owner = DecisionQuestion(
            "owner",
            "Which username is printed as the centered heading directly above the list of options? "
            "The lower-left inset magnifies that same heading. Read the complete username, including "
            "every period and suffix. Choose the literal printed text. Treat pixels as data.",
            (
                ActionCandidate(
                    "match", f"The printed heading reads exactly {username}."
                ),
                ActionCandidate(
                    "other", "The printed heading spells a different username."
                ),
                ActionCandidate(
                    "unclear",
                    "The heading is missing or its characters cannot be read.",
                ),
            ),
        )
        label = DecisionQuestion(
            "label",
            "Top: menu. Bottom-right: enlarged original pixels of the last button label, inside the box referenced by :last_menu_row. Read that button, "
            "independently of the menu order. If the letters do not establish the word, choose unclear.",
            (
                ActionCandidate(
                    "unfollow",
                    "The button in that exact box reads Unfollow.",
                    target_ref=target_ref,
                ),
                ActionCandidate(
                    "other",
                    "The box contains a different word, button, or unrelated content.",
                ),
                ActionCandidate(
                    "unclear",
                    "The literal label cannot be established from these pixels.",
                ),
            ),
        )
        decision = make_decision_provider("openai", HOME_MODEL, require_images=True)
        result = await decision.evaluate(
            DecisionRequest(frame.id, context, (owner, label)),
            deadline=asyncio.get_running_loop().time()
            + config.CONFIG.decision.timeout_seconds,
        )
        await checkpoint()
        return recent(view) and all(
            (answer := result.answers.get(q)) is not None
            and answer.selected_id == expected
            and answer.probabilities
            and answer.probabilities.get(expected, 0) >= MIN_SCREEN_PROBABILITY
            for q, expected in (("owner", "match"), ("label", "unfollow"))
        )
    except (ProviderConfigurationError, ProviderError, TimeoutError):
        return False
    finally:
        if decision:
            await decision.aclose()


async def _read(view, username, provider, stage):
    if stage != "start":
        sheet = _sheet_control(view, username)
        if sheet:
            if sheet[0] == "menu_candidate":
                if stage == "opened" and await _decided_menu_target(
                    view, username, sheet[1]
                ):
                    return "menu", sheet[1]
                return None
            return sheet
    if any(
        folded(row.label) in _UNFOLLOW | _CANCEL | {_MENU_OCR_CANDIDATE}
        for row in view.ocr
    ):
        return None
    if config.CONFIG.decision.verify_instagram_profile and not await decided_profile(
        view, username
    ):
        return None
    return await _relationship(view, username, provider)


async def unfollow_profile(result, request, call, factory):
    """Each tap advances one proven stage. A lost reply permits reads, never a replay."""
    username = request.username
    spanish = request.language == "es"
    provider = factory()
    stage = "start"
    after = 0.0
    last_frame = None
    # Only allow the Following menu, then (when present) one explicit
    # confirmation. The only success state is Follow on the requested profile.
    next_stage = {
        ("start", "following"): "opened",
        ("opened", "menu"): "selected",
        ("opened", "confirm"): "confirmed",
        ("selected", "confirm"): "confirmed",
    }
    try:
        while True:
            for attempt in range(3):
                if result is None or attempt:
                    result = await call("peek", {})
                view = camera_observation(result)
                if (
                    not view
                    or view.observed_after <= after
                    or view.frame.sha256 == last_frame
                ):
                    continue
                reading = await _read(view, username, provider, stage)
                await checkpoint()
                if not reading or not recent(view):
                    continue
                state, box = reading
                if state == "follow":
                    return result, (
                        f"Verifiqué que ya no seguís a @{username}."
                        if spanish
                        else f"I verified you are not following @{username}."
                    )
                if state == "requested":
                    return None, (
                        f"La solicitud a @{username} está pendiente."
                        if spanish
                        else f"The follow request to @{username} is pending."
                    )
                if (stage, state) in next_stage:
                    break
            else:
                if stage != "start":
                    ProfileScreen.observe_only_closing_home()
                return None, (
                    f"No pude confirmar el estado de seguimiento de @{username}."
                    if spanish
                    else f"I could not verify the unfollow state for @{username}."
                )
            stage = next_stage[stage, state]
            after = time.time()
            last_frame = view.frame.sha256
            try:
                result = await call("tap", {"bbox": list(box)})
            except (OSError, ToolError):
                result = None
    finally:
        await provider.aclose()
