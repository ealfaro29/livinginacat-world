from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest

from entity.entity import dispatcher
from entity.entity.instagram import instagram_composer_language
from entity.entity.tasks import Tasks


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("nuevo post", "es"),
        ("Un nuevo post", "es"),
        ("¡Abrí un nuevo post en Instagram!", "es"),
        ("por favor, abre el creador de publicaciones de Instagram", "es"),
        ("Abrir una nueva publicacion", "es"),
        ("quiero un nuevo post", "es"),
        ("hacé un nuevo post en Instagram", "es"),
        ("haz un nuevo post", "es"),
        ("New post", "en"),
        ("Please open a new feed post on Instagram.", "en"),
        ("Open Instagram’s New post screen", "en"),
        ("start a new Instagram post", "en"),
        (None, None),
        ("abre el último post en Instagram", None),
        ("dale like al post más nuevo de @gato en Instagram", None),
        ("no abras un nuevo post", None),
        ("¿nuevo post?", None),
        ("abrí un nuevo post y volvé a inicio", None),
        ("publicá esta imagen en Instagram", None),
        ("post this image on Instagram", None),
        ("open a new post on X", None),
        ("open Instagram and publish a new post", None),
        ("open @gato on Instagram", None),
    ],
)
def test_composer_only_commands(text, language):
    assert instagram_composer_language(text) == language


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["done", "failed"])
async def test_queued_composer_holds_the_verified_picker_only_on_success(
    tmp_path, monkeypatch, outcome
):
    tasks = Tasks(tmp_path / "tasks.sqlite3")
    tasks.submit("Abrí un nuevo post", "composer-start")
    rig = NS(ready=True, hardware_ready=True, calibration=NS(precision_verified=True))
    phone = NS(
        list_tools=AsyncMock(return_value=[NS(name="peek")]),
        call_tool=AsyncMock(
            return_value=NS(
                is_error=False, structured_content={"status": "done", "moved": False}
            )
        ),
    )
    gesture = AsyncMock(return_value=(outcome, "Resultado del selector"))
    monkeypatch.setattr(dispatcher, "open_instagram_composer", gesture)
    assert await dispatcher.run_next(tasks, rig, phone)
    assert gesture.await_args.args[:2] == ("es", {"peek"})
    last = tasks.snapshot(operator=True)["last"]
    assert (last["state"], last["result"]) == (outcome, "Resultado del selector")
    if outcome == "done":
        phone.call_tool.assert_not_awaited()
    else:
        phone.call_tool.assert_awaited_once_with("entity_home_fast", {})
