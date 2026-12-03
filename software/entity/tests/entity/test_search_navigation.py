import asyncio
import time
from types import SimpleNamespace as NS

import pytest
from board_phone import Phone, shortcuts_page_view

from entity.common.listing import LISTING_HEADER, format_row
from entity.contract.dto import AssistantMessage, ImageBlock, ToolCall
from entity.contract.observation import OBSERVATION_META
from entity.entity import dispatcher

TERM = "¿Café + C++? ☕"
TITLE = "Una guía de programación"
BRANDS = {"Instagram": "Accounts", "YouTube": "Shorts", "X": "Latest"}
HOSTS = {"Instagram": "www.instagram.com", "YouTube": "m.youtube.com", "X": "x.com"}


SEARCH_LABELS = {"Instagram": "SearchGram", "YouTube": "SearchTube", "X": "SearchX"}
HOME_ICONS = {
    "ProfileGram": (0.385, 0.468),
    "SearchGram": (0.154, 0.468),
    "SearchTube": (0.154, 0.70),
    "SearchX": (0.154, 0.584),
}


HOME = object()
PREPARE = "entity_prepare_shortcut_clipboard"
SHORTCUT = "entity_tap_home_shortcut"
RECEIPT = "entity_shortcut_clipboard_receipt"
EXPLICIT_SEARCH = [PREPARE, SHORTCUT, RECEIPT, SHORTCUT, "peek"]


class SearchPhone(Phone):
    report_name = "inspect_search_screen"

    async def list_tools(self):
        return [
            *await super().list_tools(),
            NS(name="long_press", description="hold", input_schema={}),
            NS(name="swipe", description="swipe", input_schema={}),
            *(
                NS(name=n, description="", input_schema={})
                for n in (
                    "entity_prepare_shortcut_clipboard",
                    "entity_shortcut_clipboard_receipt",
                    "entity_tap_home_shortcut",
                )
            ),
        ]

    def view(self):
        if self.frames[self.index] == ["First Home Screen"]:
            labels = [
                ("Mail", 0.38, 0.16),
                ("Notes", 0.60, 0.16),
                ("Calculator", 0.83, 0.16),
                ("Alfonsito", 0.38, 0.40),
            ]
            listing = "\n".join(
                [
                    LISTING_HEADER,
                    *(
                        format_row(
                            i,
                            "text",
                            name,
                            (x - 0.04, y - 0.012, x + 0.04, y + 0.012),
                            0.99,
                        )
                        for i, (name, x, y) in enumerate(labels)
                    ),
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
        if self.frames[self.index] is HOME:
            return shortcuts_page_view(merged=True)
        return super().view()

    async def generate_structured(self, history, spec, *, thinking):
        # The shared launcher reads only the Home screens, never result evidence.
        page = self.frames[self.index]
        if page is HOME:
            raise AssertionError("The labeled Home Screen must be recognized locally")
        elif page == ["First Home Screen"]:
            data = {"screen": "other_home", "shortcut_style": "none", "icon_id": -1}
        else:
            data = {"screen": "unclear", "shortcut_style": "none", "icon_id": -1}
        return NS(value=data, failure=None)

    async def call_tool(self, name, args):
        frame = self.frames[self.index]

        def payload(**data):
            return NS(is_error=False, structured_content=data, content=[])

        assert name != "send_to_clipboard"
        if name == "entity_prepare_shortcut_clipboard":
            self.queries.append(name)
            self.copied = args["text"]
            return payload(ticket="current")
        if name == "entity_shortcut_clipboard_receipt":
            self.queries.append(name)
            assert args == {"ticket": "current"} and self.touches[-1] == "Clipboard"
            return payload(status=getattr(self, "receipt", "fetched"))
        if name == "entity_tap_home_shortcut":
            self.queries.append(name)
            if frame is not HOME:
                return payload(status="wrong_page", moved=False)
            label = args["label"]
            assert label in {*HOME_ICONS, "Clipboard"}
            self.touches.append(label)
            if label != "Clipboard":
                self.index += 1
            return payload(status="tapped", moved=True)
        if name == "swipe":
            self.queries.append(name)
            assert frame == ["First Home Screen"] and args["direction"] == "left"
            self.index += 1
            return self.view()
        if name == "tap" and frame is HOME:
            self.queries.append(name)
            x0, y0, x1, y1 = args["bbox"]
            x, y = (x0 + x1) / 2, (y0 + y1) / 2
            hits = [
                label
                for label, (cx, cy) in HOME_ICONS.items()
                if abs(x - cx) < 0.04 and abs(y - cy) < 0.032
            ]
            assert len(hits) == 1, (args, hits)
            self.touches.append(hits[0])
            self.index += 1
            return self.view()
        if name != "long_press":
            return await super().call_tool(name, args)
        result = await super().call_tool("tap", args)
        self.queries[-1] = "long_press"
        return result


def run(phone, instruction):
    return asyncio.run(dispatcher.run_request(instruction, phone, lambda: phone))


def results(app, query=TERM, title=TITLE, web=False):
    return [HOSTS[app] if web else app, query, BRANDS[app], title]


def report(app, query=TERM, title=TITLE, web=False, **extra):
    return {
        "screen": "destination",
        "service": app,
        "surface": "web" if web else "native",
        "host": HOSTS[app] if web else "",
        "query": query,
        "populated": True,
        "query_id": 1,
        "evidence": title,
        "evidence_id": 3,
        "result_state": "results",
        **extra,
    }


@pytest.mark.parametrize("app", BRANDS)
@pytest.mark.parametrize("web", [False, True])
def test_open_exact_verified_search_in_app_or_on_official_site(
    observation_blocks, app, web
):
    phone = SearchPhone(
        observation_blocks,
        [HOME, results(app, web=web)],
        [report(app, web=web)],
    )
    assert run(phone, f"Search {app} for «{TERM}»") == (
        "done",
        f"I verified the search for “{TERM}” on {app}.",
    )
    assert phone.queries == EXPLICIT_SEARCH
    assert phone.touches == ["Clipboard", SEARCH_LABELS[app]] and phone.copied == TERM


@pytest.mark.parametrize("app", BRANDS)
def test_clipboard_search_verifies_without_returning_or_replacing_clipboard(
    observation_blocks, app
):
    class ClipboardPhone(SearchPhone):
        async def chat(self, history, tools):
            assert "without transcribing clipboard text" in history[0].content
            return await super().chat(history, tools)

    empty = "No se encontraron resultados"
    phone = ClipboardPhone(
        observation_blocks,
        [HOME, results(app, "privado", empty)],
        [report(app, "", empty, result_state="empty")],
    )
    assert run(phone, f"Buscá lo que copié en {app}") == (
        "done",
        f"Confirmé la búsqueda con el portapapeles del iPhone en {app}.",
    )
    assert phone.queries == [SHORTCUT, "peek"]


@pytest.mark.parametrize(
    "case",
    [
        "misspelling",
        "different_case",
        "wrong_service",
        "suggestion",
        "missing_result",
        "login",
        "blocked",
        "login_background",
        "chrome_only",
        "spoofed_host",
        "wrong_host_role",
        "query_is_only_brand",
        "uncorroborated_empty",
    ],
)
def test_unverified_search_never_starts_the_remaining_action(observation_blocks, case):
    app = "YouTube"
    labels = results(app)
    read = report(app)
    query = TERM
    if case == "misspelling":
        labels[1] = "¿Café + C? ☕"
    elif case == "different_case":
        read["query"] = TERM.swapcase()
    elif case == "wrong_service":
        read["service"] = "Instagram"
    elif case == "suggestion":
        read["screen"] = "unclear"
    elif case == "missing_result":
        read["evidence_id"] = -1
    elif case == "login":
        labels = ["YouTube", "Password", "Sign in"]
    elif case == "blocked":
        read["screen"] = "blocked"
    elif case == "login_background":
        labels.extend(["Sign in", "Password"])
    elif case == "chrome_only":
        labels[3] = read["evidence"] = "Search"
    elif case == "spoofed_host":
        labels = results(app, web=True)
        labels[0] += ".example.org"
        read = report(app, web=True)
    elif case == "wrong_host_role":
        query = "m.youtube.com"
        labels = ["Other", query, "Shorts", TITLE]
        read = report(app, query, web=True)
    elif case == "query_is_only_brand":
        query = "YouTube"
        labels = ["Other", query, "", TITLE]
        read = report(app, query)
    elif case == "uncorroborated_empty":
        read.update(result_state="empty", evidence="No results")
    phone = SearchPhone(observation_blocks, [HOME, labels], [read] * 3)
    assert (
        run(phone, f"Search for «{query}» on YouTube and open the first result")[0]
        == "failed"
    )
    assert phone.touches == ["Clipboard", "SearchTube"]


@pytest.mark.parametrize(
    "term", ["Shortcut not found", "502 Bad gateway", "Search X", "X ready"]
)
def test_error_words_in_a_real_query_do_not_break_results(observation_blocks, term):
    phone = SearchPhone(
        observation_blocks, [HOME, results("X", term)], [report("X", term)]
    )
    assert run(phone, f'Search X for "{term}"')[0] == "done"


@pytest.mark.parametrize(
    "label", ["Search", "Buscar en YouTube", "Resultados para «»", ""]
)
def test_clipboard_requires_an_actually_populated_field(observation_blocks, label):
    phone = SearchPhone(
        observation_blocks,
        [HOME, results("YouTube", label)],
        [report("YouTube", "")] * 3,
    )
    assert run(phone, "search YouTube for the contents of my clipboard")[0] == "failed"
    assert phone.queries.count(SHORTCUT) == 1


def test_only_expected_one_time_external_app_open_confirmation(observation_blocks):
    prompt = "Allow “Entity YouTube Search” to open “Safari”?"
    phone = SearchPhone(
        observation_blocks,
        [
            HOME,
            [prompt, "Allow Once", "Always Allow"],
            results("YouTube", web=True),
        ],
        [{"screen": "open_safari", "evidence": prompt}, report("YouTube", web=True)],
    )
    assert run(phone, f"Busca «{TERM}» en YouTube")[0] == "done"
    assert phone.touches == ["Clipboard", "SearchTube", "Allow Once"]


def test_pwa_tile_without_dedicated_home_page_never_opens(observation_blocks):
    phone = SearchPhone(
        observation_blocks,
        [["Actions", "Search X", "Instagram ready", "Search from clipboard"]],
    )
    assert run(phone, f"Search X for «{TERM}»")[0] == "failed"
    assert not phone.touches


@pytest.mark.parametrize(
    "clipboard,pasted,success",
    [
        (False, TERM, True),
        (False, "different", False),
        (True, "private term", True),
        (True, "Search", False),
    ],
)
def test_instagram_paste_recovery_verifies_text_before_submit(
    observation_blocks, clipboard, pasted, success
):
    app = "Instagram"
    empty = ["Instagram", "Search", "Reels"]
    editing = ["Instagram", pasted, "Accounts", "keyboard", "", "", "", "", "Search"]
    state = report(
        app, "", populated=False, result_state="unknown", evidence="", evidence_id=-1
    )
    screens = [
        HOME,
        empty,
        empty,
        [*empty, "Paste"],
        editing,
        results(app, pasted),
    ]
    decision = state | {
        "screen": "keyboard_submit",
        "query": "" if clipboard else pasted,
        "control_id": 8,
        "populated": True,
    }
    reads = [
        state | {"screen": "empty_field"},
        state | {"screen": "focused_empty"},
        state | {"screen": "paste_menu", "control_id": 3},
        decision,
        report(app, "" if clipboard else pasted) if success else decision,
    ]
    phone = SearchPhone(observation_blocks, screens, reads)
    task = (
        "Buscá lo que copié en Instagram"
        if clipboard
        else f"Search Instagram for «{TERM}»"
    )
    assert (run(phone, task)[0] == "done") == success
    prefix = [SHORTCUT, "peek"] if clipboard else EXPLICIT_SEARCH
    assert phone.queries[: len(prefix) + 2] == [*prefix, "tap", "long_press"]
    assert phone.touches == [
        *([] if clipboard else ["Clipboard"]),
        "SearchGram",
        "Search",
        "Search",
        "Paste",
        *(["Search"] if success else []),
    ]
    assert phone.queries.count(PREPARE) == (0 if clipboard else 1)


def test_compound_search_passes_only_explicit_continuation_and_attached_camera_frame(
    observation_blocks,
):
    class Compound(SearchPhone):
        async def chat(self, history, tools):
            if tools[0]["name"] == self.report_name:
                return await super().chat(history, tools)
            assert history[1].content == "open the first result"
            assert "requested search on X" in history[0].content
            if len(history) == 4:
                assert any(isinstance(part, ImageBlock) for part in history[-1].content)
                call = ToolCall("select", "tap", {"bbox": [0.15, 0.29, 0.72, 0.34]})
            else:
                call = ToolCall(
                    "finish",
                    "finish_task",
                    {"outcome": "done", "summary": "Opened the first result."},
                )
            return AssistantMessage("", [call], "tool_use")

    phone = Compound(
        observation_blocks,
        [HOME, results("X"), ["An opened post"]],
        [report("X")],
    )
    assert run(phone, f"Search for «{TERM}» on X and open the first result") == (
        "done",
        "Opened the first result.",
    )
    assert phone.touches == ["Clipboard", "SearchX", TITLE]


@pytest.mark.parametrize("end_of_prompt", [" and read your contacts?", None])
def test_abbreviated_permission_evidence_cannot_expand_approval(
    observation_blocks, end_of_prompt
):
    prefix = "Allow Entity YouTube Search to open Safari"
    prompt = (
        [prefix + end_of_prompt]
        if end_of_prompt
        else [prefix, "and read your contacts?"]
    )
    phone = SearchPhone(
        observation_blocks,
        [HOME, [*prompt, "Allow Once"]],
        [{"screen": "open_safari", "evidence": prefix + "?"}] * 3,
    )
    assert run(phone, f"Search YouTube for «{TERM}»")[0] == "failed"
    assert phone.touches == ["Clipboard", "SearchTube"]


def test_compound_clipboard_search_cannot_change_clipboard_during_handoff(
    observation_blocks,
):
    class Compound(SearchPhone):
        async def chat(self, history, tools):
            if tools[0]["name"] == self.report_name:
                return await super().chat(history, tools)
            assert "send_to_clipboard" not in {tool["name"] for tool in tools}
            assert history[1].content == "read the first title"
            return AssistantMessage(
                "",
                [
                    ToolCall(
                        "done", "finish_task", {"outcome": "done", "summary": TITLE}
                    )
                ],
                "tool_use",
            )

    phone = Compound(
        observation_blocks,
        [HOME, results("YouTube", "private")],
        [report("YouTube", "")],
    )
    assert run(
        phone, "Search for what I copied on YouTube and read the first title"
    ) == ("done", TITLE)
    assert phone.queries == [SHORTCUT, "peek"]


def test_no_results_must_be_read_on_a_specific_search(observation_blocks):
    msg = "No results found"
    phone = SearchPhone(
        observation_blocks,
        [HOME, results("Instagram", TERM, msg)],
        [report("Instagram", TERM, msg, result_state="empty")],
    )
    assert run(phone, f"Search Instagram for «{TERM}»")[0] == "done"
    assert phone.touches == ["Clipboard", "SearchGram"] and phone.copied == TERM


def test_imitation_page_cannot_claim_native_service_when_camera_shows_other_host(
    observation_blocks,
):
    screen = ["not-youtube.example", "YouTube", TERM, "Shorts", TITLE]
    forged = report("YouTube", query_id=2, evidence_id=4)
    phone = SearchPhone(observation_blocks, [HOME, screen], [forged] * 3)
    assert run(phone, f"Search YouTube for «{TERM}»")[0] == "failed"


@pytest.mark.parametrize(
    "prompt,success",
    [
        ("Open this page in YouTube?", True),
        ("Open YouTube and allow account access?", False),
    ],
)
def test_generic_open_button_only_confirms_named_app_launch(
    observation_blocks, prompt, success
):
    phone = SearchPhone(
        observation_blocks,
        [HOME, [prompt, "Open"], results("YouTube")],
        [{"screen": "open_youtube", "evidence": prompt}, report("YouTube")],
    )
    assert (run(phone, f"Search YouTube for «{TERM}»")[0] == "done") == success
    assert phone.touches == ["Clipboard", "SearchTube", *(["Open"] if success else [])]


@pytest.mark.parametrize("app", BRANDS)
def test_unrecognized_home_cannot_swipe_or_tap(observation_blocks, app):
    phone = SearchPhone(observation_blocks, [["First Home Screen"]], [])
    assert run(phone, f"Search {app} for «{TERM}»")[0] == "failed"
    assert not phone.touches and "swipe" not in phone.queries


def test_failed_clipboard_fetch_stops_before_opening_a_search(observation_blocks):
    phone = SearchPhone(observation_blocks, [HOME])
    phone.receipt = "expired"
    assert run(phone, f"Search X for «{TERM}»")[0] == "failed"
    assert phone.queries == [PREPARE, SHORTCUT, RECEIPT] and phone.touches == [
        "Clipboard"
    ]
