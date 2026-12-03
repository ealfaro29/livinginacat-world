"""Read the bound upload and its native Photos receipt using its scoped credential."""

import asyncio
from io import BytesIO
from tempfile import SpooledTemporaryFile

import httpx
from PIL import Image, ImageOps

_ORIGIN = "https://entity.livinginacat.world"
_MAX_BYTES = 90_000_000


def _thumbnail(stream):
    stream.seek(0)
    with Image.open(stream, formats=["PNG", "JPEG"]) as photo:
        if photo.width * photo.height > 64_000_000:
            raise ValueError("Publication image exceeds the decoding limit")
        photo.thumbnail((800, 800))
        frame = ImageOps.exif_transpose(photo).convert("RGBA")
        background = Image.new("RGB", frame.size, "white")
        background.paste(frame, mask=frame.getchannel("A"))
        output = BytesIO()
        background.save(output, format="JPEG", quality=88)
        return output.getvalue()


async def publication_asset(tasks, task_id, *, image=False):
    media_id, token = tasks.publication_reference(task_id)
    path = f"/api/bridge/publication/{media_id}/" + ("image" if image else "state")
    async with (
        httpx.AsyncClient(
            base_url=_ORIGIN, timeout=20, follow_redirects=False
        ) as client,
        client.stream(
            "GET", path, headers={"Authorization": f"Bearer {token}"}
        ) as response,
    ):
        response.raise_for_status()
        if not image:
            await response.aread()
            receipt = response.json()
            if receipt.get("id") != media_id or receipt.get("state") not in {
                "waiting",
                "importing",
                "saved",
                "unconfirmed",
            }:
                raise ValueError("Invalid publication receipt")
            return receipt["state"]
        size = int(response.headers.get("Content-Length", 0))
        if (
            response.headers.get("Content-Type") not in {"image/jpeg", "image/png"}
            or not 0 < size <= _MAX_BYTES
        ):
            raise ValueError("Invalid publication image")
        with SpooledTemporaryFile(max_size=2_000_000) as local:
            async for chunk in response.aiter_bytes():
                if local.tell() + len(chunk) > size:
                    raise ValueError("Publication image size mismatch")
                local.write(chunk)
            if local.tell() != size:
                raise ValueError("Incomplete publication image")
            return await asyncio.to_thread(_thumbnail, local)
