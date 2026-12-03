import base64

import pytest

from entity.contract.dto import AssistantMessage, ImageBlock, ToolCall
from entity.entity import dispatcher, publication_media
from entity.entity.execution_control import bind_execution
from entity.entity.instagram_publication import publication_request
from entity.entity.tasks import Tasks
from tests.entity.board_phone import Phone

NAME = "alfonsito-y-su-primera-imagen.png"
MEDIA = {"id": "image_12345", "name": NAME, "token": "c" * 64, "waiting": True}
TEXT = "Post this image on Instagram"
SCOPE = "Entity Clean Photos deletes all photos and videos from the photo library on Alfonsito’s dedicated iPhone."
EMPTY = "Galería vacía / Gallery empty"
DELETE = "Allow Entity Clean Photos to delete 2 photos?"
SCREENS = {
    "home": ["Alfonsito", "Instagram", "Photos", "Safari", "Settings"],
    "bridge": ["Alfonsito", "Actions", "Waiting"],
    "media_board": ["Actions", "Save to Photos", "Image ready"],
    "media_review": [
        "Alfonsito Photos",
        "alfonsito-y-su-",
        "primera-imagen.png",
        "Save to Photos",
    ],
    "instagram_feed": ["Instagram", "Create"],
    "picker": ["New post", "Next"],
    "review": ["New post", "Write a caption…", "Share"],
    "caption_editor": ["Write a caption…", "Done"],
    "caption_menu": ["Paste"],
    "editor_done": ["An exact caption.", "Done"],
    "review_caption": ["New post", "An exact caption.", "Share"],
    "posted": ["Instagram", "Your post has been shared."],
    "return_media": ["Alfonsito Photos", "Return to Alfonsito"],
    "clean_board": ["Actions", "Clean gallery", "Cleanup ready"],
    "clean_review": ["Clean gallery", SCOPE, "Open cleanup shortcut"],
    "system_delete": [DELETE, "Cancel", "Delete"],
    "shortcut_result": ["Entity Clean Photos", EMPTY, "OK"],
    "photos": ["Library", "No Photos or Videos"],
}
ROUTE = [
    "home",
    "bridge",
    "media_board",
    "media_review",
    "home",
    "instagram_feed",
    "picker",
    "review",
    "posted",
    "home",
    "return_media",
    "bridge",
    "clean_board",
    "clean_review",
    "system_delete",
    "shortcut_result",
    "home",
    "photos",
]


class PublicationPhone(Phone):
    report_name = "inspect_publication_screen"

    def __init__(self, blocks, route, views=None):
        self.views = {**SCREENS, **(views or {})}
        self.route = route
        super().__init__(blocks, [self.views[state] for state in route])
        self.reports_by_screen = {}
        self.fail_on = None
        self.clipboard = []
        self.asset_states = []
        self.asset_calls = []
        self.photo = base64.b64decode(blocks()[0]["data"])
        self.tasks = None
        self.task_id = None
        self.stages_at_touch = {}

    async def asset(self, tasks, task_id, *, image=False):
        assert tasks is self.tasks and task_id == self.task_id
        self.asset_calls.append("image" if image else "state")
        if image:
            return self.photo
        if self.asset_states:
            return self.asset_states.pop(0)
        return (
            "saved"
            if "Save to Photos" in self.touches
            and self.touches.count("Save to Photos") >= 2
            else "waiting"
        )

    async def list_tools(self):
        from types import SimpleNamespace

        return [*await super().list_tools(), SimpleNamespace(name="long_press")]

    async def call_tool(self, name, args):
        screen = self.route[self.index]
        if name == "send_to_clipboard":
            self.clipboard.append(args["text"])
        result = await super().call_tool("tap" if name == "long_press" else name, args)
        if name in ("tap", "long_press"):
            self.stages_at_touch[(screen, self.touches[-1])] = self.tasks.publication(
                self.task_id
            )["stage"]
            if (screen, self.touches[-1]) == self.fail_on:
                raise OSError("lost after contact")
        return result

    async def chat(self, history, tools):
        assert [tool["name"] for tool in tools] == [self.report_name]
        prompt = history[-1].content[0].text
        images = [part for part in history[-1].content if isinstance(part, ImageBlock)]
        if prompt.startswith(("Prepare one", "Did native Instagram")):
            assert (
                len(images) == 2 and base64.b64decode(images[1].data_b64) == self.photo
            )
        else:
            assert len(images) == 1
        screen = self.route[self.index]
        visible = self.frames[self.index]
        data = {
            "screen": "app",
            "control": "none",
            "control_id": -1,
            "evidence_id": -1,
            "evidence": "",
            "caption": "",
            "caption_visible": False,
            "choice_match": False,
            "selected_match": False,
            "single_feed_post": False,
            "whole_library": False,
        }

        def control(action, index):
            data.update(control=action, control_id=index)

        def evidence(index):
            data.update(evidence=visible[index], evidence_id=index)

        if prompt.startswith("Identify Home") and screen == "home":
            name = next(
                app
                for app in ("Alfonsito", "Instagram", "Fotos")
                if f"for {app}," in prompt
            )
            data.update(screen="home")
            control(
                "app_icon",
                visible.index(
                    "Photos" if name == "Fotos" and "Photos" in visible else name
                ),
            )
        elif screen == "instagram_feed":
            data.update(screen="instagram_feed")
            control("create", 1)
        elif screen == "picker":
            data.update(screen="picker", selected_match=True, single_feed_post=True)
            control("next", 1)
        elif screen in ("review", "review_caption"):
            data.update(
                screen="review",
                selected_match=True,
                single_feed_post=True,
                caption_visible=True,
                caption="An exact caption." if screen == "review_caption" else "",
            )
            control(
                "caption_field" if self.clipboard and screen == "review" else "share",
                1 if self.clipboard and screen == "review" else 2,
            )
        elif screen in ("caption_editor", "editor_done", "caption_menu"):
            data.update(
                screen="caption_menu" if screen == "caption_menu" else "caption_editor",
                caption_visible=True,
                caption="An exact caption." if screen == "editor_done" else "",
            )
            control(
                {
                    "caption_editor": "caption_field",
                    "editor_done": "done",
                    "caption_menu": "paste",
                }[screen],
                1 if screen == "editor_done" else 0,
            )
        elif screen == "posted":
            data.update(screen="published")
            evidence(1)
        elif screen == "system_delete":
            data.update(screen="cleanup_delete")
            evidence(0)
            control("delete", 2)
        elif screen == "shortcut_result":
            data.update(screen="cleanup_receipt")
            evidence(1)
        elif screen == "photos":
            data.update(screen="photos_library", whole_library=True)
            evidence(1)
        data.update(self.reports_by_screen.get(screen, {}))
        return AssistantMessage(
            "", [ToolCall("read", self.report_name, data)], "tool_use"
        )

    def bind(self, tmp_path, monkeypatch, text=TEXT):
        self.tasks = Tasks(tmp_path / "tasks.db")
        self.task_id = self.tasks.submit(text, "request01", publication=MEDIA)
        assert self.tasks.claim_due()["id"] == self.task_id
        monkeypatch.setattr(publication_media, "publication_asset", self.asset)
        return self

    @property
    def stage(self):
        return self.tasks.publication(self.task_id)["stage"]

    async def execute(self, text=TEXT):
        with bind_execution(self.tasks, self.task_id):
            return await dispatcher.run_request(text, self, lambda: self)


@pytest.mark.parametrize(
    ("text", "language", "caption"),
    [
        ("Posteá esta imagen en Instagram", "es", ""),
        ("Publicá esta imagen en Instagram con el texto «¡Hola!»", "es", "¡Hola!"),
        ('Post this image on Instagram with the caption "Hello!"', "en", "Hello!"),
        ("Publish the attached photo on the Instagram feed.", "en", ""),
    ],
)
def test_literal_direct_feed_commands(text, language, caption):
    request = publication_request(text)
    assert (request.language, request.caption) == (language, caption)


@pytest.mark.parametrize(
    "text",
    [
        "Do not post this image on Instagram",
        "How can I post the photo on Instagram?",
        "Prepare a draft on Instagram",
        "Post this image on Instagram as a draft",
        "Abrí @chatgptricks en Instagram y dale like al post más nuevo",
        "Publicá esta imagen en Instagram y luego agregale música",
        "Post a Story on Instagram",
        "Si se ve bien, publicá esta imagen en Instagram",
        "Publicá esta imagen en Instagram con el texto inventado",
        'Post this image on Instagram with the caption "hello" and delete everything',
    ],
)
def test_other_requests_cannot_arm_a_publication(text):
    assert publication_request(text) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("caption", [False, True])
async def test_bound_photo_published_then_cleaned_once(
    observation_blocks, tmp_path, monkeypatch, caption
):
    route = ROUTE.copy()
    text = TEXT
    if caption:
        text += ' with the caption "An exact caption."'
        after = route.index("review") + 1
        route[after:after] = [
            "caption_editor",
            "caption_menu",
            "editor_done",
            "review_caption",
        ]
    phone = PublicationPhone(observation_blocks, route).bind(
        tmp_path, monkeypatch, text
    )
    outcome, summary = await phone.execute(text)
    assert (outcome, phone.stage) == ("done", "cleaned"), (
        summary,
        phone.route[phone.index],
        phone.touches,
    )
    assert phone.clipboard == (["An exact caption."] if caption else [])
    assert phone.asset_calls == ["image", "state", "state", "state"]
    assert (
        phone.stages_at_touch[("review_caption" if caption else "review", "Share")]
        == "share_attempted"
    )
    assert (
        phone.stages_at_touch[("clean_review", "Open cleanup shortcut")] == "cleaning"
    )
    assert phone.touches.count("Share") == phone.touches.count("Delete") == 1
    assert phone.touches[-1] == "Photos"
    assert phone.closed


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("screen", "overrides", "texts", "stage", "never"),
    [
        (
            "media_board",
            {},
            ["Actions", "Save to Photos", "Enter manually"],
            "media_pending",
            "Save to Photos",
        ),
        (
            "media_review",
            {},
            ["Alfonsito Photos", "another.png", "Save to Photos"],
            "media_pending",
            "Instagram",
        ),
        ("picker", {"selected_match": False}, None, "media_saved", "Share"),
        ("review", {"selected_match": False}, None, "media_saved", "Share"),
        ("review", {"caption_visible": False}, None, "media_saved", "Share"),
        ("review", {"single_feed_post": False}, None, "media_saved", "Share"),
        ("review", {"caption": "another"}, None, "media_saved", "Share"),
        ("review", {}, ["Story", "Write a caption…", "Share"], "media_saved", "Share"),
        ("posted", {}, ["Instagram", "Sharing…"], "share_attempted", "Clean gallery"),
        ("posted", {"screen": "app"}, None, "share_attempted", "Clean gallery"),
        (
            "clean_board",
            {},
            ["Actions", "Clean gallery", "Run manually"],
            "published",
            "Open cleanup shortcut",
        ),
        (
            "clean_review",
            {},
            ["Clean gallery", "Remove a file", "Open cleanup shortcut"],
            "published",
            "Open cleanup shortcut",
        ),
        (
            "system_delete",
            {},
            ["Allow this shortcut full access to Photos?", "Cancel", "Delete"],
            "cleaning",
            "Delete",
        ),
        (
            "system_delete",
            {},
            [
                DELETE,
                "Cancel",
                "Delete",
                "This also deletes the photos from all your devices.",
            ],
            "cleaning",
            "Delete",
        ),
        (
            "system_delete",
            {},
            [DELETE, "Cancel", "Delete", "Se eliminarán de la fototeca compartida."],
            "cleaning",
            "Delete",
        ),
        (
            "shortcut_result",
            {},
            ["Entity Clean Photos", "Quedan elementos / Items remain", "OK"],
            "cleaning",
            "Photos",
        ),
        (
            "shortcut_result",
            {},
            ["Some other shortcut", EMPTY, "OK"],
            "cleaning",
            "Photos",
        ),
        (
            "shortcut_result",
            {},
            ["Entity Clean Photos", "Gallery empty", "OK"],
            "cleaning",
            "Photos",
        ),
        ("shortcut_result", {"screen": "app"}, None, "cleaning", "Photos"),
        ("photos", {"whole_library": False}, None, "cleaning", None),
        ("photos", {}, ["Recently Deleted", "No Photos or Videos"], "cleaning", None),
        ("photos", {}, ["Library", "2 Photos"], "cleaning", None),
    ],
)
async def test_missing_evidence_stops_before_next_step(
    observation_blocks, tmp_path, monkeypatch, screen, overrides, texts, stage, never
):
    async def no_sleep(_):
        pass

    monkeypatch.setattr("entity.entity.instagram_publication.asyncio.sleep", no_sleep)
    phone = PublicationPhone(
        observation_blocks, ROUTE, {screen: texts} if texts else {}
    ).bind(tmp_path, monkeypatch)
    phone.reports_by_screen[screen] = overrides
    outcome, summary = await phone.execute()
    assert (outcome, phone.stage) == ("failed", stage), (summary, phone.touches)
    assert never is None or never not in phone.touches
    if stage in {"published", "cleaning"}:
        assert "Instagram confirmed the post. Cleanup remains pending." in summary
    assert phone.touches.count("Share") <= 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("screen", "button", "stage"),
    [("review", "Share", "share_attempted"), ("system_delete", "Delete", "cleaning")],
)
async def test_lost_physical_reply_never_replays_commit(
    observation_blocks, tmp_path, monkeypatch, screen, button, stage
):
    phone = PublicationPhone(observation_blocks, ROUTE).bind(tmp_path, monkeypatch)
    phone.fail_on = (screen, button)
    assert (await phone.execute())[0] == "failed"
    assert phone.stage == stage
    before = phone.touches.copy()
    assert (await phone.execute())[0] == "failed"
    assert phone.touches == before
    assert phone.touches.count("Share") == 1


@pytest.mark.asyncio
async def test_unavailable_bound_image_never_opens_phone(
    observation_blocks, tmp_path, monkeypatch
):
    phone = PublicationPhone(observation_blocks, ROUTE).bind(tmp_path, monkeypatch)
    phone.photo = b"not an image"
    assert (await phone.execute())[0] == "failed"
    assert phone.stage == "media_pending" and not phone.queries


@pytest.mark.asyncio
async def test_missing_binding_or_unsupported_post_never_enters_generic_dispatch(
    observation_blocks,
):
    phone = Phone(observation_blocks, [["Home"]])
    for text in [TEXT, "Post this photo on Instagram and then share it again"]:
        assert (
            await dispatcher.run_request(
                text, phone, lambda: pytest.fail("generic provider")
            )
        )[0] == "failed"
    assert not phone.queries


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "previous",
    [
        ["Clean gallery", "Actions", "Open cleanup shortcut", "Back to Actions"],
        ["Alfonsito Photos", "Save to Photos", "Back to Actions"],
        ["iPhone shortcuts", "Install Entity Clean Photos", "Back to Actions"],
    ],
)
async def test_previous_tasks_review_returns_to_actions_before_current_tile(
    observation_blocks, tmp_path, monkeypatch, previous
):
    route = ROUTE.copy()
    route[1:2] = ["old_page"]
    route[10:12] = ["old_page"]
    phone = PublicationPhone(observation_blocks, route, {"old_page": previous}).bind(
        tmp_path, monkeypatch
    )
    assert (await phone.execute())[0] == "done"
    assert phone.touches.count("Back to Actions") == 2
    assert phone.touches.count("Open cleanup shortcut") == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "states",
    [["saved"], ["waiting", "unconfirmed"], ["waiting", "waiting", "unconfirmed"]],
)
async def test_import_must_be_new_and_acknowledged_by_native_shortcut(
    observation_blocks, tmp_path, monkeypatch, states
):
    async def no_sleep(_):
        pass

    monkeypatch.setattr("entity.entity.instagram_publication.asyncio.sleep", no_sleep)
    phone = PublicationPhone(observation_blocks, ROUTE).bind(tmp_path, monkeypatch)
    phone.asset_states = states
    assert (await phone.execute())[0] == "failed"
    assert phone.stage == "media_pending" and "Instagram" not in phone.touches


@pytest.mark.asyncio
async def test_only_caption_observed_in_the_composer_may_be_shared(
    observation_blocks, tmp_path, monkeypatch
):
    text = TEXT + ' with the caption "An exact caption."'
    route = ROUTE.copy()
    after = route.index("review") + 1
    route[after:after] = [
        "caption_editor",
        "caption_menu",
        "editor_done",
        "review_caption",
    ]
    phone = PublicationPhone(
        observation_blocks,
        route,
        {"review_caption": ["New post", "An almost exact caption.", "Share"]},
    ).bind(tmp_path, monkeypatch, text)
    assert (await phone.execute(text))[0] == "failed"
    assert "Share" not in phone.touches
    assert phone.stage == "media_saved"


@pytest.mark.asyncio
async def test_unauthorized_or_missing_camera_control_cannot_become_share(
    observation_blocks, tmp_path, monkeypatch
):
    phone = PublicationPhone(
        observation_blocks, ROUTE, {"instagram_feed": ["Instagram", "Share"]}
    ).bind(tmp_path, monkeypatch)
    assert (await phone.execute())[0] == "failed"
    assert "Share" not in phone.touches
    assert phone.stage == "media_saved"


@pytest.mark.asyncio
async def test_spanish_surface_end_to_end(observation_blocks, tmp_path, monkeypatch):
    translations = {
        "Actions": "Acciones",
        "Waiting": "Esperando",
        "Save to Photos": "Guardar en Fotos",
        "Image ready": "Imagen preparada",
        "Alfonsito Photos": "Fotos de Alfonsito",
        "Return to Alfonsito": "Volver a Alfonsito",
        "Create": "Crear",
        "New post": "Nueva publicación",
        "Next": "Siguiente",
        "Share": "Compartir",
        "Your post has been shared.": "Se compartió tu publicación.",
        "Clean gallery": "Limpiar galería",
        "Cleanup ready": "Limpieza preparada",
        SCOPE: "Entity Clean Photos elimina todas las fotos y todos los videos de la fototeca del iPhone dedicado a Alfonsito.",
        "Open cleanup shortcut": "Abrir atajo de limpieza",
        DELETE: "¿Permitir que Entity Clean Photos elimine 2 fotos?",
        "Cancel": "Cancelar",
        "Delete": "Eliminar",
        "OK": "Aceptar",
        "Photos": "Fotos",
        "Library": "Fototeca",
        "No Photos or Videos": "No hay fotos ni videos",
    }
    text = "Posteá esta imagen en Instagram"
    views = {
        key: [translations.get(label, label) for label in labels]
        for key, labels in SCREENS.items()
    }
    phone = PublicationPhone(observation_blocks, ROUTE, views).bind(
        tmp_path, monkeypatch, text
    )
    phone.asset_states = ["waiting", "saved", "saved"]
    outcome, summary = await phone.execute(text)
    assert (outcome, phone.stage) == ("done", "cleaned"), (summary, phone.touches)
    assert summary.startswith("Instagram confirmó")
    assert phone.touches.count("Compartir") == phone.touches.count("Eliminar") == 1


@pytest.mark.asyncio
async def test_operator_stop_between_selection_and_final_share_propagates(
    observation_blocks, tmp_path, monkeypatch
):
    from entity.entity.execution_control import TaskStopped

    phone = PublicationPhone(observation_blocks, ROUTE).bind(tmp_path, monkeypatch)
    read = phone.chat

    async def stop(history, tools):
        result = await read(history, tools)
        if phone.route[phone.index] == "review":
            phone.tasks.control(phone.task_id, "stop")
        return result

    phone.chat = stop
    with pytest.raises(TaskStopped):
        await phone.execute()
    assert "Share" not in phone.touches
    assert phone.stage == "media_saved"
