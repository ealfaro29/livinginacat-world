import asyncio
import time
from types import SimpleNamespace as NS

import pytest
from board_phone import Phone, shortcuts_page_view

from entity.common.listing import LISTING_HEADER, format_row
from entity.contract.dto import AssistantMessage, ImageBlock, ToolCall
from entity.contract.observation import OBSERVATION_META
from entity.entity import dispatcher
from entity.entity.instagram_navigation import ASK

USER = "chatgptricks"
OPEN = "Open @chatgptricks on Instagram"
COMPOUND = "abre @chatgptricks en instagram y dale like al post mas nuevo"
HOME = ["Mail", "Notes", "Calculator", "Alfonsito", "Messages", "Safari", "Settings"]
PAGES = {
    "app": ["Alfonsito", "Photos", "Actions", "Waiting"],
    "home": HOME,
    "editing": ["Edit", "Done", *HOME],
    "shortcuts": [
        "Safari",
        "Entity Media",
        "ProfileGram",
        "SearchGram",
        "SearchTube",
        "SearchX",
        "Clipboard",
    ],
    "empty": ["Shortcuts", ASK, "Text", "Cancel", "OK"],
    "focused": ["Shortcuts", ASK, "Text", "Cancel", "OK"],
    "menu": ["Shortcuts", ASK, "Text", "Paste", "Cancel", "OK"],
    "populated": ["Shortcuts", ASK, USER, "Cancel", "OK"],
    "permission": [
        "Allow “Entity Instagram” to open “Instagram”?",
        "Don’t Allow",
        "Allow Once",
        "Always Allow",
    ],
    "profile": [USER, "Posts", "1.2M followers", "Following", "Recent post"],
    "post": [USER, "Just now", "Liked"],
}
ROUTE = [
    "shortcuts",
    "shortcuts",
    "empty",
    "menu",
    "populated",
    "profile",
]


class InstagramPhone(Phone):
    report_name = "inspect_instagram_screen"

    def __init__(self, blocks, route=ROUTE, views=None, *, username=USER):
        self.route = list(route)
        self.username = username
        pages = {
            **PAGES,
            "populated": [*PAGES["populated"][:2], username, *PAGES["populated"][3:]],
            "profile": [username, *PAGES["profile"][1:]],
            **(views or {}),
        }
        super().__init__(blocks, [pages[page] for page in route])
        self.reads = {}
        self.recorded_rows = {}
        self.commands = []
        self.lost_after = None
        self.ticket = "request-current"
        self.receipts = ["fetched"]
        self.fast_reports = {}
        self.generic = False

    def view(self):
        if (
            self.route[self.index] == "shortcuts"
            and self.frames[self.index] == PAGES["shortcuts"]
        ):
            return shortcuts_page_view(merged=True)
        page = self.route[self.index]
        values = self.frames[self.index]
        if page in self.recorded_rows:
            rows = self.recorded_rows[page]
        elif page == "editing":
            rows = [
                ("Edit", (0.05, 0.018, 0.22, 0.055), 0.99),
                ("Done", (0.735, 0.020, 0.918, 0.057), 0.99),
                *HOME_ROWS,
            ]
        elif page == "home" and values == HOME:
            rows = HOME_ROWS
        else:
            return super().view()
        listing = "\n".join(
            [
                LISTING_HEADER,
                *(format_row(i, "text", *row) for i, row in enumerate(rows)),
            ]
        )
        image, elements = self.blocks(listing=listing)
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
                NS(**elements),
            ],
        )

    async def list_tools(self):
        return [
            *(t for t in await super().list_tools() if t.name != "send_to_clipboard"),
            NS(name="long_press", description="", input_schema={}),
            NS(name="swipe", description="", input_schema={}),
            *(
                NS(name=n, description="", input_schema={})
                for n in (
                    "entity_prepare_shortcut_clipboard",
                    "entity_shortcut_clipboard_receipt",
                    "entity_tap_home_shortcut",
                )
            ),
        ]

    async def call_tool(self, name, args):
        self.commands.append((name, args))
        page = self.route[self.index]
        assert name != "send_to_clipboard"

        def payload(**data):
            return NS(is_error=False, structured_content=data, content=[])

        if name == "entity_prepare_shortcut_clipboard":
            assert args == {"text": self.username} and not self.touches
            return payload(ticket=self.ticket)
        if name == "entity_shortcut_clipboard_receipt":
            assert args == {"ticket": self.ticket} and self.touches[-1] == "Clipboard"
            return payload(status=self.receipts.pop(0))
        if name == "entity_tap_home_shortcut":
            label = args["label"]
            reports = self.fast_reports.get(label, [])
            default = (
                ("tapped", True)
                if page == "shortcuts" and self.frames[self.index] == PAGES["shortcuts"]
                else ("wrong_page", False)
            )
            status, moved = reports.pop(0) if reports else default
            if moved:
                self.touches.append(label)
                self.index += 1
            return payload(status=status, moved=moved)
        if name == "swipe":
            pytest.fail("The phone has one Home Screen")
        if name == "tap" and page == "editing":
            left, top, right, bottom = args["bbox"]
            assert (0.7 < (left + right) / 2 < 0.94) and (
                0.01 < (top + bottom) / 2 < 0.08
            )
            self.touches.append("Done editing")
            self.index += 1
            result = self.view()
        elif name in {"tap", "long_press"} and page in self.recorded_rows:
            left, top, right, bottom = args["bbox"]
            middle_x, middle_y = (left + right) / 2, (top + bottom) / 2
            hits = [
                label
                for label, (a, b, c, d), _ in self.recorded_rows[page]
                if a <= middle_x <= c and b <= middle_y <= d
            ]
            assert len(hits) == 1
            self.touches.append(hits[0])
            self.index += 1
            result = self.view()
        elif (
            name == "tap"
            and page == "shortcuts"
            and self.frames[self.index] == PAGES["shortcuts"]
        ):
            left, top, right, bottom = args["bbox"]
            center = (left + right) / 2, (top + bottom) / 2
            icons = {"Clipboard": (0.154, 0.12), "ProfileGram": (0.385, 0.468)}
            hits = [
                name
                for name, point in icons.items()
                if center == pytest.approx(point, abs=0.025)
            ]
            assert len(hits) == 1
            self.touches.append(hits[0])
            self.index += 1
            result = self.view()
        else:
            result = await super().call_tool(
                "tap" if name == "long_press" else name, args
            )
        if self.lost_after == (name, page):
            raise OSError("lost gesture report")
        return result

    async def generate_structured(self, history, spec, *, thinking):
        assert thinking == "off" and spec.name == self.report_name
        reply = await self.chat(history, [spec.tool()])
        return NS(value=spec.decoder(reply.tool_calls[0].arguments), failure=None)

    async def chat(self, history, tools):
        if tools[0]["name"] != self.report_name:
            assert self.generic and self.route[self.index] in {"profile", "post"}
            assert history[1].content == "dale like al post mas nuevo"
            assert (
                "@chatgptricks" in history[0].content and "pinned" in history[0].content
            )
            if self.route[self.index] == "profile":
                assert any(isinstance(p, ImageBlock) for p in history[-1].content)
                call = ToolCall("select", "tap", {"bbox": [0.15, 0.37, 0.72, 0.42]})
            else:
                call = ToolCall(
                    "finish",
                    "finish_task",
                    {
                        "outcome": "done",
                        "summary": "El post más reciente ya tenía el corazón marcado.",
                    },
                )
            return AssistantMessage("", [call], "tool_use")
        page = self.route[self.index]
        visible = self.frames[self.index]
        data = {
            "screen": "app",
            "shortcut_style": "none",
            "icon_id": -1,
            "field_id": -1,
            "control_id": -1,
            "focused": False,
            "field_box": [],
            "username": "",
            "evidence": "",
        }
        if page == "home":
            data["screen"] = "other_home"
        elif page == "shortcuts":
            data.update(
                screen="shortcuts_home",
                shortcut_style="widget",
                icon_id=2,
                evidence="Shortcuts",
            )
        elif page in {"empty", "focused", "populated"}:
            data.update(
                screen="input",
                field_id=2,
                control_id=4,
                focused=True,
                username=visible[2] if page == "populated" else "",
            )
        elif page == "menu":
            data.update(screen="paste_menu", control_id=3)
        elif page == "profile":
            data.update(screen="destination", username=self.username, evidence="1.2M followers")
        elif page == "permission":
            data.update(screen="open_instagram", evidence=visible[0])
        data.update(self.reads.get(page, {}))
        return AssistantMessage(
            "", [ToolCall("inspect", self.report_name, data)], "tool_use"
        )


def run(phone, instruction=OPEN):
    return asyncio.run(dispatcher.run_request(instruction, phone, lambda: phone))


def names(phone):
    return [name for name, _ in phone.commands]


@pytest.mark.parametrize("instruction", [OPEN, "abre chatgptricks en instagram"])
def test_single_home_launches_profilegram_without_paging(
    observation_blocks, instruction
):
    phone = InstagramPhone(observation_blocks, ROUTE)
    outcome, summary = run(phone, instruction)
    assert outcome == "done" and "@chatgptricks" in summary
    assert names(phone) == [
        "entity_prepare_shortcut_clipboard",
        "entity_tap_home_shortcut",
        "entity_shortcut_clipboard_receipt",
        "entity_tap_home_shortcut",
        "peek",
        "long_press",
        "tap",
        "tap",
    ]
    assert phone.touches == ["Clipboard", "ProfileGram", "Text", "Paste", "OK"]
    assert phone.closed


def test_unrelated_app_returns_to_home_once_before_using_both_shortcuts(
    observation_blocks,
):
    phone = InstagramPhone(
        observation_blocks, ["app", *ROUTE[:-1], "permission", "profile"]
    )
    assert run(phone) == ("done", "I verified the @chatgptricks profile in Instagram.")
    assert names(phone).count("home_screen") == 1 and "swipe" not in names(phone)
    assert phone.touches == [
        "Clipboard",
        "ProfileGram",
        "Text",
        "Paste",
        "OK",
        "Allow Once",
    ]


def test_single_home_taps_clipboard_then_instagram_without_home_or_swipe(
    observation_blocks,
):
    phone = InstagramPhone(observation_blocks)
    assert run(phone)[0] == "done"
    assert "home_screen" not in names(phone) and "swipe" not in names(phone)
    assert phone.commands[:4] == [
        ("entity_prepare_shortcut_clipboard", {"text": USER}),
        ("entity_tap_home_shortcut", {"label": "Clipboard"}),
        ("entity_shortcut_clipboard_receipt", {"ticket": phone.ticket}),
        ("entity_tap_home_shortcut", {"label": "ProfileGram"}),
    ]


def test_confirm_focus_when_keyboard_initially_closed(observation_blocks):
    route = ROUTE.copy()
    route.insert(route.index("empty") + 1, "focused")
    phone = InstagramPhone(observation_blocks, route)
    phone.reads["empty"] = {"focused": False}
    assert run(phone)[0] == "done"
    assert phone.touches == [
        "Clipboard",
        "ProfileGram",
        "Text",
        "Text",
        "Paste",
        "OK",
    ]


@pytest.mark.parametrize(
    ("instruction", "remaining", "agent_instruction"),
    [
        ("Busca @tbnalfaro en instagram y siguelo", "siguelo", None),
        ("Look up @tbnalfaro on Instagram and follow them", "follow them", None),
        (
            "Buscá en Instagram @tbnalfaro pero no lo sigas",
            "no lo sigas",
            "no lo sigas",
        ),
        (
            "Busca @tbnalfaro en Instagram y síguelo y luego leé su biografía",
            "síguelo y luego leé su biografía",
            "leé su biografía",
        ),
    ],
)
def test_handle_search_opens_verified_profile_before_handing_off_each_action(
    observation_blocks,
    monkeypatch,
    instruction,
    remaining,
    agent_instruction,
):
    calls = []

    class AccountPhone(InstagramPhone):
        async def chat(self, history, tools):
            if tools[0]["name"] == self.report_name:
                return await super().chat(history, tools)
            assert self.route[self.index] == "profile"
            assert history[1].content == agent_instruction
            assert "requested profile @tbnalfaro" in history[0].content
            assert any(isinstance(part, ImageBlock) for part in history[-1].content)
            assert any(
                "tbnalfaro" in getattr(part, "text", "") for part in history[-1].content
            )
            calls.append(("agent", history[1].content))
            return AssistantMessage(
                "",
                [
                    ToolCall(
                        "finish",
                        "finish_task",
                        {"outcome": "done", "summary": "Revisión completada."},
                    )
                ],
                "tool_use",
            )

    phone = AccountPhone(observation_blocks, username="tbnalfaro")

    async def inspect_profile_follow(view, request, call, factory):
        assert phone.route[phone.index] == "profile"
        assert phone.touches == ["Clipboard", "ProfileGram", "Text", "Paste", "OK"]
        assert request.username == "tbnalfaro" and request.continuation == remaining
        assert any(p.type == "image" for p in view.content)
        assert any("tbnalfaro" in getattr(p, "text", "") for p in view.content)
        calls.append(("follow", request.continuation))
        return view, "Estado de seguimiento confirmado."

    monkeypatch.setattr(dispatcher, "follow_profile", inspect_profile_follow)
    assert run(phone, instruction)[0] == "done"
    expected = [] if remaining == "no lo sigas" else [("follow", remaining)]
    if agent_instruction:
        expected.append(("agent", agent_instruction))
    assert calls == expected
    assert phone.commands[:4] == [
        ("entity_prepare_shortcut_clipboard", {"text": "tbnalfaro"}),
        ("entity_tap_home_shortcut", {"label": "Clipboard"}),
        ("entity_shortcut_clipboard_receipt", {"ticket": phone.ticket}),
        ("entity_tap_home_shortcut", {"label": "ProfileGram"}),
    ]


def test_compound_hands_only_remaining_action_and_verified_profile_to_runner(
    observation_blocks,
):
    phone = InstagramPhone(observation_blocks, [*ROUTE, "post"])
    phone.generic = True
    # A listing and blank image cannot establish the grid or the newest cover.
    # Stay on the verified profile even when the model offers a thumbnail.
    assert run(phone, COMPOUND) == (
        "failed",
        "No pude identificar la primera publicación sin fijar en la cuadrícula del perfil.",
    )
    assert phone.touches == [
        "Clipboard",
        "ProfileGram",
        "Text",
        "Paste",
        "OK",
    ]
    assert "Actions" not in phone.touches


@pytest.mark.parametrize("page", ["empty", "menu", "populated"])
def test_obscured_username_prompt_is_observed_again_before_contact(
    observation_blocks, page
):
    phone = InstagramPhone(observation_blocks)
    original = phone.view
    obscured = False

    def with_carriage():
        nonlocal obscured
        if phone.route[phone.index] != page or obscured:
            return original()
        obscured = True
        full = phone.frames[phone.index]
        partial = list(full)
        partial[1] = "Instagram"
        phone.frames[phone.index] = partial
        try:
            return original()
        finally:
            phone.frames[phone.index] = full

    phone.view = with_carriage
    assert run(phone)[0] == "done"
    assert obscured and names(phone).count("peek") == 2
    assert phone.touches == ["Clipboard", "ProfileGram", "Text", "Paste", "OK"]


# Cropped bounding boxes from the iPhone's bilingual Ask for Input overlay.
OCCLUDED_ROWS = [
    ("el usuario de", (0.246, 0.089, 0.595, 0.123), 0.99),
    ("m, con o sin @./", (0.299, 0.128, 0.762, 0.163), 0.97),
    ("Instagram", (0.354, 0.163, 0.646, 0.198), 0.99),
    ("with or without", (0.403, 0.197, 0.808, 0.231), 0.99),
    ("Text", (0.114, 0.312, 0.253, 0.344), 0.99),
    ("Cancel", (0.175, 0.413, 0.375, 0.446), 0.99),
]


def layout_row(text, x, y):
    return text, (x - 0.03, y - 0.012, x + 0.03, y + 0.012), 0.99


KEYBOARD = [
    layout_row(letter, x, y)
    for letters, y in [("QWE", 0.62), ("ASD", 0.70)]
    for x, letter in zip((0.10, 0.20, 0.30), letters, strict=True)
]
NATIVE_QUESTION = [
    layout_row("Pegá el usuario de", 0.35, 0.11),
    layout_row("Instagram, con o sin @. /", 0.43, 0.145),
    layout_row("Paste the Instagram", 0.38, 0.18),
    layout_row("username. with or without", 0.46, 0.22),
]
NATIVE_BUTTONS = [layout_row("Cancel", 0.27, 0.43), layout_row("Done", 0.71, 0.43)]


def autofill_rows(spanish=False):
    menu, placeholder, cancel, done = (
        ("Autorrelleno", "Texto", "Cancelar", "Listo")
        if spanish
        else ("AutoFill", "Text", "Cancel", "Done")
    )
    return [
        *NATIVE_QUESTION,
        layout_row(menu, 0.19, 0.26),
        layout_row(placeholder, 0.20, 0.33),
        layout_row(cancel, 0.28, 0.43),
        layout_row(done, 0.72, 0.43),
        *KEYBOARD,
    ]


@pytest.mark.parametrize(
    ("spanish", "home"), [(False, "shortcuts"), (True, "shortcuts")]
)
def test_autofill_only_cancels_once_and_visually_confirms_home(
    observation_blocks, spanish, home
):
    phone = InstagramPhone(observation_blocks, [*ROUTE[:4], home])
    phone.recorded_rows["menu"] = autofill_rows(spanish)
    outcome, message = run(phone, "abre chatgptricks en instagram" if spanish else OPEN)
    assert outcome == "failed"
    assert (
        "confirmé la pantalla de Inicio" if spanish else "verified the Home Screen"
    ) in message
    assert phone.touches == [
        "Clipboard",
        "ProfileGram",
        "Text",
        "Cancelar" if spanish else "Cancel",
    ]
    assert names(phone)[-3:] == ["long_press", "peek", "tap"]


@pytest.mark.parametrize("lost", [None, ("tap", "menu"), ("long_press", "empty")])
@pytest.mark.asyncio
async def test_autofill_failure_keeps_shared_closure_passive(
    observation_blocks, tmp_path, lost
):
    from entity.entity.tasks import Tasks

    phone = InstagramPhone(observation_blocks, [*ROUTE[:4], "empty"])
    phone.recorded_rows["menu"] = autofill_rows()
    phone.lost_after = lost
    tasks = Tasks(tmp_path / "tasks.db")
    task_id = tasks.submit(OPEN, "autofill")
    rig = NS(ready=True, hardware_ready=True, calibration=NS(precision_verified=True))
    closing = []

    async def call_close(name, arguments):
        closing.append((name, arguments))
        assert tasks.home_status(task_id) == "attempted"
        return NS(
            is_error=False, structured_content={"status": "unknown", "moved": False}
        )

    async def work(instruction, ignored):
        return await dispatcher.run_request(instruction, phone, lambda: phone)

    assert await dispatcher.run_next(tasks, rig, NS(call_tool=call_close), work)
    assert tasks.snapshot(operator=True)["last"]["state"] == "failed"
    assert closing == [("entity_home_fast", {"observe_only": True})]
    assert phone.touches == ["Clipboard", "ProfileGram", "Text"] + (
        [] if lost == ("long_press", "empty") else ["Cancel"]
    )


@pytest.mark.asyncio
async def test_pause_then_stop_before_autofill_recheck_never_cancels(
    observation_blocks, tmp_path
):
    from entity.entity.tasks import Tasks

    phone = InstagramPhone(observation_blocks, [*ROUTE[:4], "home"])
    phone.recorded_rows["menu"] = autofill_rows()
    original = phone.call_tool
    tasks = Tasks(tmp_path / "tasks.db")
    task_id = tasks.submit(OPEN, "autofill-stop")
    paused = asyncio.Event()

    async def with_pause(name, args):
        if name == "peek" and phone.route[phone.index] == "menu":
            tasks.control(task_id, "pause")
            paused.set()
        return await original(name, args)

    async def work(instruction, ignored):
        return await dispatcher.run_request(instruction, phone, lambda: phone)

    phone.call_tool = with_pause
    rig = NS(ready=True, hardware_ready=True, calibration=NS(precision_verified=True))
    worker = asyncio.create_task(dispatcher.run_next(tasks, rig, None, work))
    await asyncio.wait_for(paused.wait(), 1)
    assert tasks.control_state(task_id) == "paused"
    assert phone.touches == ["Clipboard", "ProfileGram", "Text"]
    tasks.control(task_id, "stop")
    await asyncio.wait_for(worker, 2)
    assert tasks.snapshot(operator=True)["last"]["state"] == "cancelled"
    assert phone.touches == ["Clipboard", "ProfileGram", "Text"]


def test_autofill_with_covered_upper_keyboard_needs_other_rows_and_numeric_key():
    from entity.entity.instagram_navigation import _native_prompt

    rows = [
        *autofill_rows()[: -len(KEYBOARD)],
        layout_row("W", 0.18, 0.62),
        *KEYBOARD[3:],
        *(
            layout_row(letter, x, 0.77)
            for x, letter in zip((0.19, 0.28, 0.38, 0.48), "zxcv", strict=True)
        ),
        layout_row("123", 0.17, 0.856),
    ]
    assert (
        _native_prompt(orientation_view(rows), "menu", None)["screen"]
        == "autofill_only"
    )
    assert _native_prompt(orientation_view(rows[:-1]), "menu", None) is None


def test_paste_appearing_on_second_read_proceeds_without_cancellation(
    observation_blocks,
):
    phone = InstagramPhone(observation_blocks)
    phone.recorded_rows["menu"] = autofill_rows()
    original = phone.call_tool

    async def with_paste(name, args):
        if name == "peek" and phone.route[phone.index] == "menu":
            phone.recorded_rows["menu"][4] = layout_row("Paste", 0.18, 0.26)
        return await original(name, args)

    phone.call_tool = with_paste
    assert run(phone)[0] == "done"
    assert phone.touches == ["Clipboard", "ProfileGram", "Text", "Paste", "OK"]


@pytest.mark.parametrize(
    "damage",
    [
        "question",
        "keyboard",
        "done",
        "field",
        "other_menu",
        "permission",
        "extra_cancel",
    ],
)
def test_other_sheets_and_ambiguous_menus_never_authorize_cancel(damage):
    from entity.entity.instagram_navigation import _native_prompt

    rows = autofill_rows()
    if damage == "question":
        rows[:4] = [layout_row("Enter an email address", 0.3, 0.14)]
    elif damage == "keyboard":
        rows = rows[: -len(KEYBOARD)]
    elif damage == "done":
        rows[7] = layout_row("Done", 0.72, 0.18)
    elif damage == "field":
        rows[5] = layout_row(USER, 0.20, 0.33)
    else:
        row = {
            "other_menu": layout_row("Copy", 0.52, 0.26),
            "permission": layout_row("Allow Paste", 0.58, 0.49),
            "extra_cancel": layout_row("Cancel", 0.55, 0.54),
        }[damage]
        rows.append(row)
    assert _native_prompt(orientation_view(rows), "menu", None) is None


PROFILE_ROWS = [
    layout_row(USER, 0.36, 0.085),
    *(
        layout_row(value, x, 0.21)
        for x, value in [(0.41, "2,753"), (0.63, "2.7M"), (0.83, "96")]
    ),
    *(
        layout_row(label, x, 0.245)
        for x, label in [(0.41, "posts"), (0.63, "followers"), (0.83, "following")]
    ),
    layout_row("Message", 0.46, 0.52),
]


@pytest.mark.parametrize("clipped", ["Instagram", "e Instagram", "eInstagram"])
def test_verified_native_layout_uses_ocr_without_model_after_launch(
    observation_blocks, clipped
):
    phone = InstagramPhone(observation_blocks)
    partial = list(OCCLUDED_ROWS)
    partial[2] = (clipped, *partial[2][1:])
    phone.recorded_rows.update(
        empty=[*partial, *KEYBOARD],
        menu=[
            *NATIVE_QUESTION,
            layout_row("Paste", 0.17, 0.255),
            layout_row("AutoFill", 0.42, 0.255),
            layout_row("Text", 0.19, 0.33),
            *NATIVE_BUTTONS,
            *KEYBOARD,
        ],
        populated=[
            *NATIVE_QUESTION,
            layout_row(USER, 0.29, 0.33),
            *NATIVE_BUTTONS,
            *KEYBOARD,
        ],
        profile=PROFILE_ROWS,
    )

    async def no_model(*args, **kwargs):
        pytest.fail("The numbered camera view already identifies each native control.")

    phone.generate_structured = no_model
    assert run(phone)[0] == "done"
    assert phone.touches == ["Clipboard", "ProfileGram", "Text", "Paste", "Done"]


# OCR from the standard 390×844 Shortcuts sheet, including joined words and the
# lowercase keyboard after pasting. Retain just the grounded rows of each photo.
COMPACT_QUESTION = [
    layout_row("Pega el usuario de Instagram,cono", 0.473, 0.089),
    layout_row("sin @./Paste the Instagram", 0.388, 0.119),
    layout_row("username,with orwithout@", 0.399, 0.148),
]
COMPACT_KEYS = [
    layout_row(letter, x, y)
    for letters, xs, y in [
        ("WERT", (0.18, 0.28, 0.37, 0.46), 0.69),
        ("ASDF", (0.14, 0.23, 0.33, 0.42), 0.75),
    ]
    for letter, x in zip(letters, xs, strict=True)
]
COMPACT_CANCEL = layout_row("Cancel", 0.271, 0.296)
COMPACT_DONE = layout_row("Done", 0.715, 0.295)
COMPACT_TEXT = layout_row("Text", 0.154, 0.213)
COMPACT_MENU = [layout_row("Paste", 0.132, 0.264), layout_row("AutoFill", 0.336, 0.267)]


def test_standard_display_profilegram_runs_using_the_actual_prompt_and_paste_menu(
    observation_blocks,
):
    phone = InstagramPhone(observation_blocks)
    typed_keys = [
        layout_row(letter, x, y)
        for letters, xs, y in [
            ("We", (0.16, 0.26), 0.69),
            ("adhg", (0.11, 0.31, 0.60, 0.50), 0.75),
            ("bmnC", (0.60, 0.78, 0.69, 0.40), 0.81),
        ]
        for letter, x in zip(letters, xs, strict=True)
    ]
    phone.recorded_rows.update(
        empty=[
            *COMPACT_QUESTION,
            COMPACT_TEXT,
            COMPACT_CANCEL,
            COMPACT_DONE,
            *COMPACT_KEYS,
        ],
        # In this photo Paste/AutoFill are below the field and cover Cancel.
        menu=[
            *COMPACT_QUESTION,
            COMPACT_TEXT,
            *COMPACT_MENU,
            COMPACT_DONE,
            *COMPACT_KEYS,
        ],
        populated=[
            *COMPACT_QUESTION,
            layout_row(USER, 0.243, 0.207),
            COMPACT_CANCEL,
            COMPACT_DONE,
            layout_row(f'"{USER}"', 0.175, 0.636),
            *typed_keys,
            layout_row("123", 0.139, 0.883),
        ],
        profile=PROFILE_ROWS,
    )

    async def no_model(*args, **kwargs):
        pytest.fail(
            "The visible question, field, keyboard, and controls identify these stages."
        )

    phone.generate_structured = no_model
    assert run(phone)[0] == "done"
    assert phone.touches == ["Clipboard", "ProfileGram", "Text", "Paste", "Done"]


@pytest.mark.parametrize(
    "damage",
    [
        "extra_request",
        "autofill_only",
        "other_control",
        "wrong_row",
        "permission",
        "keyboard",
    ],
)
def test_compact_edit_menu_requires_the_whole_sheet_and_both_visible_items(damage):
    from entity.entity.instagram_navigation import _native_prompt

    rows = [*COMPACT_QUESTION, COMPACT_TEXT, *COMPACT_MENU, COMPACT_DONE, *COMPACT_KEYS]
    if damage == "extra_request":
        rows[2] = layout_row("username,with orwithout@ and share contacts", 0.4, 0.148)
    elif damage == "autofill_only":
        del rows[4]
    elif damage == "other_control":
        rows[4] = layout_row("Copy", 0.132, 0.264)
    elif damage == "wrong_row":
        rows[5] = layout_row("AutoFill", 0.336, 0.19)
    elif damage == "permission":
        rows.append(layout_row("Allow Paste", 0.66, 0.42))
    else:
        del rows[-len(COMPACT_KEYS) :]
    assert _native_prompt(orientation_view(rows), "menu", None) is None


def test_compact_sheet_never_confirms_a_different_handle_or_keyboard_prediction():
    from entity.entity.instagram_navigation import _native_prompt

    rows = [
        *COMPACT_QUESTION,
        layout_row("otheruser", 0.243, 0.207),
        COMPACT_CANCEL,
        COMPACT_DONE,
        layout_row(USER, 0.18, 0.636),
        *COMPACT_KEYS,
    ]
    assert _native_prompt(orientation_view(rows), "filled", USER) is None


# The individual zero above "posts" was invisible to OCR in both optical
# observations from task 132. The nearest suggested profile also has a Follow.
EMPTY_PROFILE_132 = [
    layout_row("tbnalfaro", 0.297, 0.074),
    layout_row("784", 0.543, 0.170),
    layout_row("432", 0.790, 0.173),
    layout_row("posts", 0.359, 0.190),
    layout_row("followers", 0.580, 0.192),
    layout_row("following", 0.824, 0.194),
    layout_row("Digital creator", 0.148, 0.254),
    layout_row("Follow", 0.263, 0.300),
    layout_row("Message", 0.735, 0.305),
    layout_row("Suggested foryou", 0.193, 0.360),
    layout_row("Follow", 0.632, 0.582),
    layout_row("No posts yet", 0.500, 0.918),
]


@pytest.mark.parametrize("already_following", [False, True])
def test_zero_post_destination_hands_off_profile_locally_with_exact_title(
    observation_blocks,
    already_following,
):
    phone = InstagramPhone(observation_blocks, username="tbnalfaro")
    rows = list(EMPTY_PROFILE_132)
    if already_following:
        rows[1] = layout_row("785", 0.543, 0.170)
        rows[7] = layout_row("Following", 0.263, 0.300)
    phone.recorded_rows["profile"] = rows
    generation = phone.generate_structured

    async def inspect_before_destination(*args, **kwargs):
        assert phone.route[phone.index] != "profile"
        return await generation(*args, **kwargs)

    phone.generate_structured = inspect_before_destination
    assert run(phone, "Abrí @tbnalfaro en Instagram") == (
        "done",
        "Confirmé el perfil @tbnalfaro en Instagram.",
    )
    assert phone.touches == ["Clipboard", "ProfileGram", "Text", "Paste", "OK"]


@pytest.mark.parametrize(
    "bad",
    [
        "wrong_title",
        "handle_in_suggestions",
        "missing_empty_state",
        "empty_state_in_bio",
        "low_confidence_empty",
        "missing_follower_count",
        "conflicting_post_count",
        "message_in_suggestions",
        "following_button_without_statistic",
        "browser",
    ],
)
def test_zero_post_evidence_cannot_override_identity_or_missing_statistics(bad):
    from entity.entity.instagram_navigation import _native_profile

    rows = list(EMPTY_PROFILE_132)
    if bad in {"wrong_title", "handle_in_suggestions"}:
        rows[0] = layout_row("tbnalfar0", 0.297, 0.074)
        if bad == "handle_in_suggestions":
            rows.append(layout_row("tbnalfaro", 0.62, 0.53))
    elif bad == "missing_empty_state":
        rows.pop()
    elif bad == "empty_state_in_bio":
        rows[-1] = layout_row("No posts yet", 0.42, 0.255)
    elif bad == "low_confidence_empty":
        rows[-1] = (*rows[-1][:2], 0.45)
    elif bad == "missing_follower_count":
        del rows[1]
    elif bad == "conflicting_post_count":
        rows.append(layout_row("12", 0.33, 0.171))
    elif bad == "message_in_suggestions":
        rows[8] = layout_row("Message", 0.62, 0.58)
    elif bad == "following_button_without_statistic":
        rows[7] = layout_row("Following", 0.263, 0.300)
        del rows[5]
    else:
        rows.append(layout_row("instagram.com", 0.50, 0.035))
    view = orientation_view(rows)
    view.observed_after = time.time()
    assert _native_profile(view, "tbnalfaro") is None


def test_native_layout_rejects_wrong_field_keyboard_menu_and_destination():
    from entity.entity.instagram_navigation import _native_profile, _native_prompt

    def snap(rows):
        view = orientation_view(rows)
        view.observed_after = time.time()
        return view

    no_keyboard = [*NATIVE_QUESTION, layout_row("Text", 0.19, 0.33), *NATIVE_BUTTONS]
    assert not _native_prompt(snap(no_keyboard), "empty", None)
    assert not _native_prompt(
        snap([*no_keyboard, *KEYBOARD, layout_row("Paste", 0.17, 0.52)]), "menu", None
    )
    assert not _native_prompt(snap([*no_keyboard, *KEYBOARD]), "filled", USER)
    assert not _native_profile(snap(PROFILE_ROWS[:-1]), USER)
    assert not _native_profile(
        snap([*PROFILE_ROWS, layout_row("instagram.com", 0.40, 0.04)]), USER
    )


@pytest.mark.parametrize(("field_id", "success"), [(4, True), (1, False)])
def test_still_occluded_empty_prompt_after_passive_readback(
    observation_blocks, field_id, success
):
    phone = InstagramPhone(observation_blocks)
    phone.recorded_rows["empty"] = OCCLUDED_ROWS
    phone.reads["empty"] = {"field_id": field_id}
    assert (run(phone)[0] == "done") == success
    assert names(phone).count("peek") == 2
    assert ("long_press" in names(phone)) == success


@pytest.mark.parametrize("index", range(6))
def test_partial_prompt_requires_all_bilingual_lines_and_native_controls(index):
    from entity.entity.instagram_navigation import _partly_covered_empty_prompt

    assert _partly_covered_empty_prompt(orientation_view(OCCLUDED_ROWS))
    for text in ("Unrelated text", OCCLUDED_ROWS[index][0]):
        rows = list(OCCLUDED_ROWS)
        label, bbox, _ = rows[index]
        rows[index] = (text, bbox, 0.1 if text == label else 1.0)
        assert not _partly_covered_empty_prompt(orientation_view(rows))


@pytest.mark.parametrize(
    "failure", ["prepare", "expired", "missing", "occluded", "uncertain"]
)
def test_unverified_clipboard_stops_before_launch(observation_blocks, failure):
    phone = InstagramPhone(observation_blocks)
    if failure == "prepare":
        phone.ticket = None
    elif failure in {"expired", "missing"}:
        phone.receipts = [failure]
    else:
        phone.fast_reports["Clipboard"] = [(failure, failure == "uncertain")]
    assert run(phone, COMPOUND)[0] == "failed"
    assert "ProfileGram" not in phone.touches
    assert names(phone).count("entity_tap_home_shortcut") <= 1


def test_unavailable_memory_falls_back_to_optical_grid_for_both_icons(
    observation_blocks,
):
    phone = InstagramPhone(observation_blocks)
    for label in ("Clipboard", "ProfileGram"):
        phone.fast_reports[label] = [("unavailable", False)]
    assert run(phone)[0] == "done"
    assert phone.touches == ["Clipboard", "ProfileGram", "Text", "Paste", "OK"]
    assert names(phone).count("entity_tap_home_shortcut") == 2
    assert names(phone).count("tap") == 4


def test_clipboard_receipt_and_dismissal_are_rechecked_without_replaying_contact(
    observation_blocks, monkeypatch
):
    async def immediate(delay):
        pass

    monkeypatch.setattr("entity.entity.instagram_navigation.asyncio.sleep", immediate)
    phone = InstagramPhone(observation_blocks)
    phone.receipts = ["pending", "pending", "fetched"]
    phone.fast_reports["ProfileGram"] = [("wrong_page", False), ("tapped", True)]
    assert run(phone)[0] == "done"
    assert names(phone).count("entity_shortcut_clipboard_receipt") == 3
    assert phone.touches[:2] == ["Clipboard", "ProfileGram"]
    assert "home_screen" not in names(phone)


@pytest.mark.parametrize(
    ("page", "visible", "report", "remaining"),
    [
        ("home", ["Weather", "Clock"], {"screen": "other_home"}, "swipe"),
        (
            "shortcuts",
            ["Apps", "Weather", "Instagram", "Safari"],
            {"screen": "other_home", "shortcut_style": "none"},
            "tap",
        ),
        (
            "shortcuts",
            ["Search", "Accounts", "Instagram", "Search Instagram"],
            {"screen": "app", "shortcut_style": "none"},
            "tap",
        ),
        (
            "shortcuts",
            [
                "Actions",
                "Open URL in Safari",
                "Open Instagram profile",
                "Profile ready",
            ],
            {},
            "tap",
        ),
        (
            "shortcuts",
            ["Shortcuts", "YouTube", "Instagram Search", "Search Instagram"],
            {},
            "tap",
        ),
        ("shortcuts", ["Shortcuts", "YouTube", "Instagram", "Instagram"], {}, "tap"),
        (
            "shortcuts",
            ["Instagram", "SearchGram", "Instagram", "Safari"],
            {"shortcut_style": "none"},
            "tap",
        ),
        (
            "shortcuts",
            ["Instagram", "SearchTube", "SearchX", "Safari"],
            {"icon_id": 3},
            "tap",
        ),
        (
            "shortcuts",
            ["Shortcuts", *(["other"] * 9), "Instagram"],
            {"icon_id": 10},
            "tap",
        ),
        (
            "empty",
            ["Instagram", "Search Instagram", "Text", "Cancel", "OK"],
            {},
            "long_press",
        ),
        ("empty", None, {"username": "someone_else"}, "long_press"),
        ("empty", None, {"field_id": 3}, "long_press"),
        (
            "empty",
            None,
            {"field_id": -1, "field_box": [0.1, 0.25, 0.9, 0.35]},
            "long_press",
        ),
        ("menu", ["Instagram", "Search", "Text", "Paste", "Cancel", "OK"], {}, "Paste"),
        ("menu", None, {"control_id": 4}, "Paste"),
        (
            "populated",
            ["Shortcuts", ASK, "chatgptrick.s", "Cancel", "OK"],
            {"username": USER},
            "OK",
        ),
        ("populated", None, {"username": "chatgptrick_s"}, "OK"),
        ("populated", None, {"field_id": 1}, "OK"),
        ("populated", None, {"control_id": 3}, "OK"),
        (
            "populated",
            ["Shortcuts", "Search Instagram", USER, "Cancel", "OK"],
            {},
            "OK",
        ),
        ("profile", [USER, "Search", "Accounts"], {}, "Recent post"),
        (
            "profile",
            ["someone_else", "Posts", "Followers", "Following", USER],
            {},
            "Recent post",
        ),
        ("profile", None, {"screen": "app"}, "Recent post"),
        ("profile", None, {"username": "chatgptrick.s"}, "Recent post"),
        ("profile", None, {"screen": "unclear"}, "Recent post"),
    ],
)
def test_ambiguous_screen_cannot_start_next_action(
    observation_blocks, page, visible, report, remaining
):
    phone = InstagramPhone(
        observation_blocks,
        (["home", *ROUTE] if page == "home" else ROUTE),
        {page: visible} if visible else None,
    )
    phone.reads[page] = report
    assert run(phone, COMPOUND)[0] == "failed"
    if remaining == "tap":
        assert "ProfileGram" not in phone.touches
    else:
        assert remaining not in names(phone) and remaining not in phone.touches


@pytest.mark.parametrize(
    ("prompt", "allow"),
    [
        ("Allow “Entity Instagram” to open “Instagram”?", True),
        ("Allow “Entity Instagram” to open “Instagram” and access your photos?", False),
        ("Allow “Someone Else” to open “Instagram”?", False),
    ],
)
def test_confirm_only_single_app_opening_prompt(observation_blocks, prompt, allow):
    route = [*ROUTE[:-1], "permission", "profile"]
    phone = InstagramPhone(
        observation_blocks,
        route,
        {"permission": [prompt, "Don’t Allow", "Allow Once", "Always Allow"]},
    )
    assert (run(phone)[0] == "done") == allow
    assert (
        "Allow Once" in phone.touches
    ) == allow and "Always Allow" not in phone.touches


def test_lost_tap_does_not_replay_or_fall_back_to_search(observation_blocks):
    phone = InstagramPhone(observation_blocks)
    phone.fast_reports["ProfileGram"] = [("uncertain", True)]
    assert run(phone, COMPOUND)[0] == "failed"
    assert phone.touches == ["Clipboard", "ProfileGram"]


def test_wrapped_search_caption_is_not_the_profile_shortcut():
    from entity.entity.home_shortcuts import shortcut_page

    label = NS(
        id=1, kind="text", label="Instagram", conf=0.95, bbox=(0.2, 0.31, 0.4, 0.34)
    )
    suffix = NS(
        id=2, kind="text", label="Search", conf=0.95, bbox=(0.23, 0.342, 0.37, 0.37)
    )
    view = NS(ocr=[label, suffix], elements=[label, suffix])
    assert shortcut_page(view) is None


def test_browser_profile_cannot_trigger_continuation_even_with_matching_counters(
    observation_blocks,
):
    phone = InstagramPhone(
        observation_blocks,
        ROUTE,
        {"profile": ["instagram.com", USER, "Posts", "Followers", "Following"]},
    )
    assert run(phone, COMPOUND)[0] == "failed"
    assert phone.touches == ["Clipboard", "ProfileGram", "Text", "Paste", "OK"]


def orientation_view(rows):
    from entity.common.listing import Element

    return NS(
        ocr=tuple(
            Element(i, "text", label, bbox, conf)
            for i, (label, bbox, conf) in enumerate(rows)
        )
    )


BRIDGE_ROWS = [
    ("iPhone", (0.56, 0.07, 0.72, 0.10), 0.91),
    ("Actions", (0.27, 0.09, 0.44, 0.12), 0.99),
    ("connected", (0.57, 0.10, 0.80, 0.13), 1.0),
    ("Alfonsito", (0.30, 0.52, 0.70, 0.57), 0.98),
    ("Waiting", (0.41, 0.60, 0.60, 0.63), 1.0),
    ("Photos", (0.43, 0.67, 0.58, 0.69), 0.98),
]
HOME_ROWS = [
    ("Calculator", (0.73, 0.15, 0.93, 0.17), 0.99),
    ("Mail", (0.33, 0.15, 0.42, 0.18), 0.98),
    ("Notes", (0.54, 0.15, 0.66, 0.17), 0.99),
    ("Alfonsito", (0.30, 0.39, 0.47, 0.41), 0.99),
]
MERGED_HOME = (*HOME_ROWS[:3], ("Alfonsito Contacts", (0.30, 0.39, 0.70, 0.42), 0.99))


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        (BRIDGE_ROWS, "app"),
        (HOME_ROWS, None),
        (MERGED_HOME, None),
        (BRIDGE_ROWS[:-1], None),
        ([*HOME_ROWS, ("Cancel", (0.25, 0.48, 0.52, 0.53), 1.0)], None),
        (
            [
                (t, (0.25, i * 0.1 + 0.12, 0.50, i * 0.1 + 0.17), c)
                for i, (t, _, c) in enumerate(HOME_ROWS)
            ],
            None,
        ),
        ([*HOME_ROWS[:3], ("Alfonsito", HOME_ROWS[3][1], 0.5)], None),
    ],
)
def test_uses_replayed_bridge_and_home_geometry_without_a_model(rows, expected):
    from entity.entity.instagram_navigation import _orientation

    assert _orientation(orientation_view(rows)) == expected


def test_native_schema_rejects_unknown_or_missing_screen():
    from entity.entity.instagram_navigation import SCREEN_SPEC

    for invalid in ("other_home", {}, {"screen": "somewhere"}):
        with pytest.raises(ValueError, match="recognized Instagram screen"):
            SCREEN_SPEC.decoder(invalid)


def test_mcp_rejection_logs_only_the_cause(observation_blocks, caplog):
    import logging

    from entity.contract.observation import OBSERVATION_META

    phone = InstagramPhone(observation_blocks, ["home", *ROUTE])
    old_view = phone.view

    def untrusted():
        result = old_view()
        result.content[0].meta[OBSERVATION_META]["quality_warning"] = (
            "Private sample warning"
        )
        return result

    phone.view = untrusted
    with caplog.at_level(logging.INFO, logger="entity.entity.instagram_navigation"):
        assert run(phone)[0] == "failed"
    assert "issue=quality_warning" in caplog.text
    assert "Private sample warning" not in caplog.text
    assert not phone.touches


def test_retired_home_layout_does_not_swipe_or_tap(observation_blocks):
    phone = InstagramPhone(observation_blocks, ["home"])
    assert run(phone)[0] == "failed"
    assert "swipe" not in names(phone) and not phone.touches


def test_photos_or_shortcuts_with_editing_buttons_cannot_authorize_done():
    from entity.entity.instagram_navigation import _home_layout

    top = [
        ("Edit", (0.05, 0.02, 0.22, 0.054), 0.99),
        ("Done", (0.73, 0.02, 0.91, 0.055), 0.99),
    ]
    for body in (
        ["Photos", "Albums", "Library"],
        [ASK, "Text", "Cancel"],
        ["Mail", "Calculator"],
    ):
        other = [
            layout_row(label, 0.45, 0.27 + i * 0.09) for i, label in enumerate(body)
        ]
        assert _home_layout(orientation_view([*top, *other]))[1] is None
    assert _home_layout(orientation_view([*top, *HOME_ROWS]))[1] is None
    assert _home_layout(orientation_view([top[0], *HOME_ROWS]))[1] is None


@pytest.mark.parametrize(
    "change", [None, "missing_item", "blocked_wallpaper", "different_grid"]
)
def test_bookmark_menu_dismisses_only_outside_verified_menu_and_icons(
    change, monkeypatch
):
    import cv2
    import numpy as np

    from entity.entity.instagram_navigation import _home_layout
    from entity.entity.safari_navigation import observation

    base = observation(shortcuts_page_view())
    im = cv2.imdecode(np.frombuffer(base.frame.data, np.uint8), cv2.IMREAD_COLOR)
    h, w = im.shape[:2]
    optical = cv2.resize(
        cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), (240, 504), interpolation=cv2.INTER_AREA
    )
    points = {
        "ProfileGram": (0.385, 0.468),
        "SearchGram": (0.154, 0.468),
        "Alfonsito": (0.846, 0.468),
        "SearchTube": (0.154, 0.70),
        "SearchX": (0.154, 0.584),
    }
    monkeypatch.setattr(
        "entity.entity.shortcut_memory.load_shortcut_memory",
        lambda: NS(reference=optical, points=points),
    )
    cv2.rectangle(
        im,
        (int(0.18 * w), int(0.29 * h)),
        (int(0.92 * w), int(0.412 * h)),
        (30, 30, 30),
        -1,
    )
    if change == "blocked_wallpaper":
        cv2.line(
            im,
            (int(0.58 * w), int(0.51 * h)),
            (int(0.65 * w), int(0.55 * h)),
            (0, 0, 0),
            8,
        )
    if change == "different_grid":
        cv2.rectangle(
            im,
            (int(0.30 * w), int(0.44 * h)),
            (int(0.47 * w), int(0.53 * h)),
            (150, 150, 150),
            -1,
        )
    rows = [
        ("Edit Home Screen", (0.35, 0.316, 0.75, 0.345), 0.99),
        ("Delete Bookmark", (0.35, 0.37, 0.75, 0.403), 0.99),
        ("SearchGram ProfileGram", (0.075, 0.51, 0.46, 0.532), 0.99),
        ("SearchTube", (0.084, 0.744, 0.23, 0.77), 0.99),
        ("SearchX", (0.093, 0.63, 0.21, 0.65), 0.99),
    ]
    if change == "missing_item":
        rows.pop(1)
    view = orientation_view(rows)
    view.frame = NS(data=cv2.imencode(".jpg", im)[1].tobytes())
    screen, box = _home_layout(view)
    if change:
        assert screen == "other_home" and box is None
    else:
        assert screen == "bookmark_menu" and box == [0.60, 0.52, 0.63, 0.54]


@pytest.mark.asyncio
async def test_bookmark_menu_never_dismissed_after_clipboard_launch():
    from entity.entity.instagram_navigation import ProfileScreen

    async def forbidden(*args):
        pytest.fail("An in-flight shortcut must keep its uncertain contact exclusive")

    phone = ProfileScreen(False, None, forbidden, set())
    assert await phone.leave_home_overlay(
        None, {"screen": "bookmark_menu", "exit_box": [0.60, 0.52, 0.63, 0.54]}
    ) == (None, {})
    assert not phone.closed_bookmark_menu


@pytest.mark.parametrize("merged", [True, False])
@pytest.mark.parametrize("shift", [(0, 0), (-0.012, -0.010)])
def test_single_home_uses_labeled_dark_tiles_and_tinted_glyphs(merged, shift):
    from entity.common.bbox import center_of
    from entity.entity.home_shortcuts import shortcut_page
    from entity.entity.safari_navigation import observation

    view = observation(shortcuts_page_view(merged=merged, shift=shift))
    page = shortcut_page(view)
    assert page
    for name, (x, y) in {
        "ProfileGram": (0.385, 0.468),
        "SearchGram": (0.154, 0.468),
        "SearchTube": (0.154, 0.700),
        "SearchX": (0.154, 0.584),
        "Clipboard": (0.154, 0.120),
        "Instagram": (0.385, 0.468),
        "Safari": (0.846, 0.700),
    }.items():
        assert center_of(page.icon_box(view, name)) == pytest.approx(
            (x + shift[0], y + shift[1]), abs=0.01
        )
    assert page.icon_box(view, "Instagram Dock") is None


@pytest.mark.parametrize("wrong", ["position", "duplicate", "foreign", "modal"])
def test_only_a_plausible_single_home_grid_can_supply_profile_coordinates(wrong):
    from entity.entity.home_shortcuts import shortcut_page
    from entity.entity.safari_navigation import observation

    view = observation(shortcuts_page_view(merged=True))
    rows = list(view.ocr)
    merged = next(r for r in rows if r.label == "SearchGram ProfileGram")
    if wrong == "duplicate":
        rows.append(merged)
    elif wrong == "foreign":
        rows = [
            r for r in rows if r.label not in ("SS Upload", "Clean", "Entity Media")
        ]
    elif wrong == "modal":
        rows.append(NS(label="Cancel", conf=0.98, bbox=(0.2, 0.39, 0.3, 0.42)))
    else:
        rows.remove(merged)
        rows.append(NS(label=merged.label, conf=0.98, bbox=(0.48, 0.568, 0.98, 0.595)))
    assert not shortcut_page(NS(ocr=rows, frame=view.frame))


@pytest.mark.parametrize(
    ("kwargs", "safe_profile"),
    [
        ({"wrong_color": "Instagram"}, False),
        ({"missing": ("Instagram",)}, False),
        ({"missing": ("SearchGram",)}, False),
        ({"missing": ("SearchTube",)}, True),
        ({"missing": ("SearchX",)}, True),
    ],
)
def test_missing_labels_and_wrong_icon_cannot_select_another_shortcut(
    kwargs, safe_profile
):
    from entity.entity.home_shortcuts import shortcut_page
    from entity.entity.safari_navigation import observation

    view = observation(shortcuts_page_view(**kwargs))
    page = shortcut_page(view)
    assert bool(page and page.icon_box(view, "ProfileGram")) == safe_profile
    if safe_profile:
        assert not page.icon_box(view, kwargs["missing"][0])


@pytest.mark.parametrize(
    ("lang", "instruction", "ask", "placeholder", "paste", "okay"),
    [
        (
            "en",
            OPEN,
            "Paste the Instagram username, with or without @.",
            "Text",
            "Paste",
            "OK",
        ),
        (
            "es",
            "Abrí @chatgptricks en Instagram",
            "Pegá el usuario de Instagram, con o sin @.",
            "Texto",
            "Pegar",
            "Aceptar",
        ),
    ],
)
def test_single_home_in_either_ui_language_transfers_before_opening_shortcut(
    observation_blocks, lang, instruction, ask, placeholder, paste, okay
):
    views = {
        "empty": ["Shortcuts", ask, placeholder, "Cancel", okay],
        "menu": ["Shortcuts", ask, placeholder, paste, "Cancel", okay],
        "populated": ["Shortcuts", ask, USER, "Cancel", okay],
    }
    phone = InstagramPhone(observation_blocks, ROUTE, views)
    outcome, summary = run(phone, instruction)
    assert outcome == "done" and summary.startswith(
        "Confirmé" if lang == "es" else "I verified"
    )
    assert phone.touches == [
        "Clipboard",
        "ProfileGram",
        placeholder,
        paste,
        okay,
    ]
    assert names(phone).count("swipe") == names(phone).count("home_screen") == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("label", "expected_center"),
    [
        ("ProfileGram", (0.385, 0.468)),
        ("SearchGram", (0.154, 0.468)),
        ("SearchTube", (0.154, 0.70)),
        ("SearchX", (0.154, 0.584)),
    ],
)
async def test_shared_single_page_launch_preserves_clipboard_and_needs_no_model(
    label, expected_center
):
    from entity.common.bbox import center_of
    from entity.entity.instagram_navigation import launch_home_shortcut

    screen = shortcuts_page_view(merged=True)
    calls = []

    async def call(name, args):
        calls.append(name)
        if name == "tap":
            assert center_of(args["bbox"]) == pytest.approx(expected_center, abs=0.012)
        return screen

    result, reason = await launch_home_shortcut(
        label,
        None,
        False,
        {"tap", "peek", "swipe", "home_screen"},
        call,
        lambda: pytest.fail("unexpected model"),
    )
    assert result is screen and not reason
    assert calls == ["peek", "tap"]
