import time
from types import SimpleNamespace as NS

from entity.common.listing import LISTING_HEADER, format_row
from entity.contract.dto import AssistantMessage, ToolCall
from entity.contract.observation import OBSERVATION_META


class Phone:
    def __init__(self, blocks, frames, reports=()):
        self.blocks = blocks
        self.frames = frames
        self.index = 0
        self.queries = []
        self.touches = []
        self.reports = list(reports)
        self.last_address = None
        self.closed = False

    async def list_tools(self):
        return [
            NS(name=name, description=name, input_schema={})
            for name in ("tap", "peek", "home_screen", "send_to_clipboard")
        ]

    def view(self):
        values = self.frames[self.index]
        rows = [
            format_row(
                i, "text", text, (0.15, 0.05 + i * 0.08, 0.72, 0.1 + i * 0.08), 0.96
            )
            for i, text in enumerate(values)
        ]
        image, listing = self.blocks(listing="\n".join([LISTING_HEADER, *rows]))
        image["_meta"][OBSERVATION_META]["observed_after"] = time.time()
        return NS(
            is_error=False,
            content=[
                NS(
                    type="image",
                    data=image["data"],
                    mime_type=image["mime_type"],
                    meta=image["_meta"],
                ),
                NS(**listing),
            ],
        )

    async def call_tool(self, name, args):
        self.queries.append(name)
        if name == "tap":
            _, top, _, _ = args["bbox"]
            i = round((top - 0.05) / 0.08)
            self.touches.append(self.frames[self.index][i])
        if name in ("tap", "home_screen") and self.index + 1 < len(self.frames):
            self.index += 1
        return self.view()

    report_name = "inspect_safari_screen"

    async def chat(self, history, tools):
        assert [s["name"] for s in tools] == [self.report_name]
        assert any(
            part.__class__.__name__ == "ImageBlock" for part in history[-1].content
        )
        data = self.reports.pop(0) if self.reports else {"screen": "unclear"}
        return AssistantMessage(
            "", [ToolCall("read", self.report_name, data)], "tool_use"
        )

    async def aclose(self):
        self.closed = True


def shortcut_grid_image(shift=(0, 0), wrong_color=None):
    """Synthetic single-page dark tiles and tinted glyphs. No private phone assets."""
    import cv2
    import numpy as np

    width, height = 500, 1082
    image = np.full((height, width, 3), 215, np.uint8)
    grid = [
        ("Clipboard", 0.154, 0.120, 132),
        ("SS Upload", 0.385, 0.120, 113),
        ("Entity Media", 0.615, 0.120, 48),
        ("Clean", 0.846, 0.120, 83),
        ("SearchGram", 0.154, 0.468, 158),
        ("ProfileGram", 0.385, 0.468, 158),
        ("Alfonsito", 0.846, 0.468, 36),
        ("SearchX", 0.154, 0.584, 82),
        ("SearchTube", 0.154, 0.700, 0),
        ("Safari", 0.846, 0.700, 108),
        ("Instagram Dock", 0.154, 0.929, 164),
        ("WhatsApp", 0.385, 0.929, 65),
        ("X", 0.615, 0.929, 0),
        ("Photos", 0.846, 0.929, 15),
    ]
    if wrong_color == "Instagram":
        wrong_color = "ProfileGram"
    for i, (name, x, y, hue) in enumerate(grid):
        x, y = x + shift[0], y + shift[1]
        cx, cy = round(width * x), round(height * y)
        cv2.rectangle(image, (cx - 40, cy - 40), (cx + 40, cy + 40), (30, 30, 30), -1)
        color = cv2.cvtColor(
            np.uint8([[[40 if wrong_color == name else hue, 150, 205]]]),
            cv2.COLOR_HSV2BGR,
        )[0, 0].tolist()
        cv2.circle(image, (cx, cy), 19, color, 6)
        cv2.putText(
            image,
            chr(65 + i),
            (cx - 12, cy + 11),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.85,
            color,
            3,
            cv2.LINE_AA,
        )
        if i < 10:
            size = cv2.getTextSize(name, cv2.FONT_HERSHEY_SIMPLEX, 0.44, 1)[0]
            cv2.putText(
                image,
                name,
                (cx - size[0] // 2, cy + 61),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.44,
                (20, 20, 20),
                1,
                cv2.LINE_AA,
            )
    return image, grid


def shortcuts_page_view(*, merged=False, shift=(0, 0), missing=(), wrong_color=None):
    import base64

    import cv2

    from entity.contract.observation import view_metadata

    image, grid = shortcut_grid_image(shift, wrong_color)
    missing = {"ProfileGram" if n == "Instagram" else n for n in missing}
    rows = []
    for name, x, y, _ in grid[:10]:
        x, y = x + shift[0], y + shift[1]
        if name in missing:
            continue
        if (
            merged
            and name in ("SearchGram", "ProfileGram")
            and not {"SearchGram", "ProfileGram"} & missing
        ):
            if name == "ProfileGram":
                continue
            label = "SearchGram ProfileGram"
            bounds = (x - 0.08, y + 0.042, 0.385 + shift[0] + 0.08, y + 0.062)
        else:
            label = name
            bounds = (x - 0.08, y + 0.042, x + 0.08, y + 0.062)
        rows.append(format_row(len(rows), "text", label, bounds, 0.98))
    ok, encoded = cv2.imencode(".jpg", image)
    assert ok
    jpeg = encoded.tobytes()
    listing = "\n".join([LISTING_HEADER, *rows])
    return NS(
        is_error=False,
        content=[
            NS(
                type="image",
                data=base64.b64encode(jpeg).decode(),
                mime_type="image/jpeg",
                meta={
                    OBSERVATION_META: view_metadata(
                        jpeg, listing, source="camera", observed_after=time.time()
                    )
                },
            ),
            NS(type="text", text=listing),
        ],
    )
