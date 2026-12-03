import json

import pytest

from entity.entity.tasks import QueueError, Tasks

TEXT = "Post this image on Instagram"
MEDIA = {
    "id": "image_12345",
    "name": "Alfonsito.png",
    "token": "e" * 64,
    "waiting": True,
}


def test_publication_is_bound_once_and_each_stage_survives_restart(tmp_path):
    tasks = Tasks(tmp_path / "tasks.sqlite")
    task_id = tasks.submit(TEXT, "request01", publication=MEDIA)
    assert (
        tasks.submit(TEXT, "request01", publication={**MEDIA, "waiting": False})
        == task_id
    )
    for binding in (None, {**MEDIA, "id": "other_img"}):
        with pytest.raises(QueueError, match="request_conflict"):
            tasks.submit(TEXT, "request01", publication=binding)
    with pytest.raises(QueueError, match="publication_media_reserved"):
        tasks.submit(TEXT, "request02", publication=MEDIA)
    assert tasks.phone_action() is None
    assert tasks.claim_due()["id"] == task_id
    assert tasks.phone_action() == {
        "id": task_id,
        "kind": "publish_media",
        "media_id": MEDIA["id"],
    }
    assert tasks.publication_reference(task_id) == (MEDIA["id"], MEDIA["token"])
    stages = (
        "media_pending",
        "media_saved",
        "share_attempted",
        "published",
        "cleaning",
    )
    for before, after in zip(stages[:-1], stages[1:], strict=True):
        assert tasks.advance_publication(task_id, before, after)
        assert not tasks.advance_publication(task_id, before, after)
    assert tasks.phone_action() == {"id": task_id, "kind": "clean_photos"}
    assert MEDIA["token"] not in json.dumps(tasks.snapshot(operator=True))
    fresh = Tasks(tasks.path)
    fresh.recover()
    assert fresh.phone_action() is None
    last = fresh.snapshot(operator=True)["last"]
    assert (last["state"], last["publication_stage"]) == ("interrupted", "cleaning")
    assert fresh.claim_due() is None
    with pytest.raises(QueueError, match="publication_media_reserved"):
        fresh.submit(TEXT, "request02", publication=MEDIA)


def test_attachment_lifecycle_and_rejected_inputs(tmp_path):
    tasks = Tasks(tmp_path / "tasks.sqlite")
    for text, media, code in [
        ("Like a post on Instagram", MEDIA, "invalid_publication"),
        (TEXT, {**MEDIA, "waiting": False}, "publication_media_unavailable"),
        (TEXT, {**MEDIA, "id": "a/b"}, "invalid_publication"),
    ]:
        with pytest.raises(QueueError, match=code):
            tasks.submit(text, "request01", publication=media)
    task_id = tasks.submit(TEXT, "request01", publication=MEDIA)
    tasks.remove_waiting(task_id)
    next_id = tasks.submit(TEXT, "request02", publication=MEDIA)
    assert tasks.claim_due()["id"] == next_id
    assert tasks.advance_publication(next_id, "media_pending", "media_saved")
    assert tasks.phone_action() is None
    tasks.control(next_id, "pause")
    assert not tasks.advance_publication(next_id, "media_saved", "share_attempted")
    with pytest.raises(ValueError, match="Invalid publication transition"):
        tasks.advance_publication(next_id, "media_saved", "cleaning")


@pytest.mark.asyncio
async def test_reference_and_receipt_are_scoped_to_one_running_task(
    tmp_path, monkeypatch
):
    from io import BytesIO

    import httpx
    from PIL import Image

    from entity.entity import publication_media

    image = BytesIO()
    Image.new("RGB", (1000, 900), "#990000").save(image, "PNG")
    payload = image.getvalue()
    tasks = Tasks(tmp_path / "tasks.sqlite")
    task_id = tasks.submit(TEXT, "request01", publication=MEDIA)
    sent_id = MEDIA["id"]

    def respond(req):
        assert req.url.host == "entity.livinginacat.world"
        assert req.headers["Authorization"] == "Bearer " + MEDIA["token"]
        if req.url.path.endswith("/state"):
            return httpx.Response(200, json={"id": sent_id, "state": "saved"})
        assert req.url.path == "/api/bridge/publication/" + MEDIA["id"] + "/image"
        return httpx.Response(
            200, headers={"Content-Type": "image/png"}, content=payload
        )

    client_class = httpx.AsyncClient
    monkeypatch.setattr(
        publication_media.httpx,
        "AsyncClient",
        lambda **kwargs: client_class(transport=httpx.MockTransport(respond), **kwargs),
    )
    with pytest.raises(QueueError, match="publication_media_unavailable"):
        await publication_media.publication_asset(tasks, task_id)
    assert tasks.claim_due()["id"] == task_id
    assert await publication_media.publication_asset(tasks, task_id) == "saved"
    thumbnail = await publication_media.publication_asset(tasks, task_id, image=True)
    with Image.open(BytesIO(thumbnail)) as ref:
        assert ref.format == "JPEG" and ref.size == (800, 720)
    sent_id = "other_media"
    with pytest.raises(ValueError, match="Invalid publication receipt"):
        await publication_media.publication_asset(tasks, task_id)
