# /// script
# requires-python = ">=3.12"
# dependencies = ["mcp==2.3.0"]
# ///
"""Alfonsito's authenticated operator queue and media inbox."""

import getpass
import hashlib
import http.client
import json
import os
import re
import stat
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

HOST = "entity.livinginacat.world"
ORIGIN = "https://" + HOST
SESSION = "/api/operator/session"
TASKS = "/entity/api/tasks"
MEDIA = "/api/media"
MEDIA_LIMIT = 90_000_000
MEDIA_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
}
LOGIN_FILE = Path.home() / ".config" / "entity" / "alfonsito-login.txt"


def credentials():
    user = os.getenv("ENTITY_OPERATOR_USER")
    password = os.getenv("ENTITY_OPERATOR_PASSWORD")
    if user and password:
        return user, password
    if not (user or password) and LOGIN_FILE.is_file():
        if LOGIN_FILE.stat().st_mode & 0o077:
            raise ValueError("Use chmod 600 on " + str(LOGIN_FILE))
        fields = {}
        for line in LOGIN_FILE.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition(" = ")
            if sep:
                fields[key] = value
        if fields.get("Usuario") and fields.get("Contraseña"):
            return fields["Usuario"], fields["Contraseña"]
    raise ValueError(
        "Configurá el acceso con --login. Configure operator access with --login."
    )


def configure_login():
    user = input("Usuario / Username: ").strip()
    password = getpass.getpass("Contraseña / Password: ")
    if not user or not password or any(c in user + password for c in "\r\n"):
        raise ValueError(
            "Usuario y contraseña requeridos. Username and password required."
        )
    LOGIN_FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", dir=LOGIN_FILE.parent, delete=False, encoding="utf-8"
    ) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(f"{ORIGIN}\nUsuario = {user}\nContraseña = {password}\n")
            stream.flush()
            os.replace(temporary, LOGIN_FILE)
        finally:
            temporary.unlink(missing_ok=True)
    print("Acceso guardado en este equipo. Operator login saved on this computer.")


class OperatorPortal:
    def __init__(self):
        self.token = None

    def request(
        self, method, path, body=None, content_type=None, *, extra_headers=None, timeout=25
    ):
        headers = {"Accept": "application/json", "User-Agent": "Entity-Operator-MCP/2"}
        if body is not None:
            headers.update({"Origin": ORIGIN, "Content-Type": content_type})
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if extra_headers is not None:
            headers.update(extra_headers)
        connection = http.client.HTTPSConnection(HOST, timeout=timeout)
        try:
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            return response.status, response.headers, response.read()
        finally:
            connection.close()

    def login(self):
        user, password = credentials()
        body = json.dumps({"username": user, "password": password}).encode("utf-8")
        status, _, raw = self.request("POST", SESSION, body, "application/json")
        try:
            session = json.loads(raw) if status == 200 else None
        except (ValueError, UnicodeError):
            session = None
        token = session.get("token") if isinstance(session, dict) else None
        if not isinstance(token, str) or not re.fullmatch(r"entity_app_[0-9a-f]{64}", token):
            raise RuntimeError(f"Acceso de operador / Operator sign-in: HTTP {status}")
        self.token = token

    def authenticated_json(self, method, path, body=None, content_type=None, **options):
        for attempt in range(2):
            if self.token is None:
                self.login()
            if hasattr(body, "seek"):
                body.seek(0)
            status, _, raw = self.request(method, path, body, content_type, **options)
            if status == 401 and attempt == 0:
                self.token = None
                continue
            try:
                data = json.loads(raw)
            except (ValueError, UnicodeError):
                data = {}
            if status != 200 or not isinstance(data, dict):
                reason = data.get("error", "") if isinstance(data, dict) else ""
                code = (
                    reason
                    if isinstance(reason, str)
                    and re.fullmatch(r"[a-z0-9_]{1,48}", reason)
                    else ""
                )
                raise RuntimeError(f"Alfonsito HTTP {status} {code}".strip())
            return data

    def queue(self, action=None):
        data = (
            self.authenticated_json("GET", TASKS)
            if action is None
            else self.authenticated_json(
                "POST", TASKS, json.dumps(action, ensure_ascii=False).encode("utf-8"),
                "application/json",
            )
        )
        if "queue" not in data:
            raise RuntimeError("Respuesta de cola inválida / Invalid queue response")
        return data

    def media(self, path=None, key=None):
        if path is None:
            data = self.authenticated_json("GET", MEDIA)
        else:
            if not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", key):
                raise ValueError("Identificador inválido / Invalid request ID")
            file = Path(path).expanduser()
            mime = MEDIA_TYPES.get(file.suffix.lower())
            if mime is None:
                raise ValueError("Formatos / Formats: JPEG, PNG, MP4, MOV")
            if not file.is_file():
                raise ValueError("Se requiere un archivo local / A local file is required")
            with file.open("rb") as stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MEDIA_LIMIT:
                    raise ValueError("Límite por archivo / File limit: 90 MB")
                sha256 = hashlib.file_digest(stream, "sha256").hexdigest()
                data = self.authenticated_json(
                    "POST", MEDIA + "/" + key, stream, mime, timeout=150,
                    extra_headers={
                        "Content-Length": str(info.st_size),
                        "X-Media-Name": quote(file.name, safe=""),
                        "X-Media-Sha256": sha256,
                    },
                )
        if "media" not in data:
            raise RuntimeError("Respuesta de medios inválida / Invalid media response")
        return data


def scheduled_epoch(value):
    if value is None:
        return None
    moment = datetime.fromisoformat(value)
    if moment.utcoffset() is None:
        raise ValueError("Incluí la zona horaria. Include a time-zone offset or Z.")
    return int(moment.timestamp())


portal = OperatorPortal()
server = MCPServer(
    "Alfonsito · Entity by Sentient",
    instructions=(
        "Use alfonsito_estado first to read live readiness and the shared queue. "
        "A status request never authorizes sending or changing a task. When the operator requests "
        "a pause, resume or stop, pass that exact current task ID to alfonsito_controlar_tarea. "
        "If the task changes, do not retarget the request. When the operator requests "
        "work, submit it once with a stable request key, reusing that key on retries. "
        "The Raspberry executes authorized work and updates the Mac app and physical MKS. "
        "An accepted task is queued. Report completion from its actual state and result. "
        "Entity verifies the return to the iPhone Home Screen as part of normal task completion. "
        "If a result starts with @home_unconfirmed_done or @home_unconfirmed_failed, "
        "report the original work outcome and the unconfirmed return separately. "
        "The original work result follows the first newline. Do not repeat completed actions. "
        "An uploaded file is waiting for the paired iPhone. Report a Photos import only when "
        "its media state is saved. Upload files explicitly requested by the operator. "
        "For an Instagram image post, upload the requested image, then submit the post once with its media_id. "
        "Inspect publication_stage if interrupted: share_attempted means check Instagram, and published/cleaning/cleaned mean the post was confirmed. Never resubmit a post to retry cleanup. "
        "Respond in the operator's language."
    ),
)


@server.tool(annotations=ToolAnnotations(readOnlyHint=True))
def alfonsito_estado() -> dict:
    """Lee la disponibilidad, la tarea actual, la cola y el último resultado. Read live state and queue."""
    return portal.queue()


@server.tool(annotations=ToolAnnotations(readOnlyHint=True))
def alfonsito_medios() -> dict:
    """Lee los envíos y su confirmación de Fotos. Read media transfers and Photos receipts."""
    return portal.media()


@server.tool(annotations=ToolAnnotations(idempotentHint=True))
def alfonsito_cargar_medio(ruta: str, solicitud_id: str) -> dict:
    """Envía un archivo local autorizado (JPEG, PNG, MP4, MOV; 90 MB). Upload one authorized local file to the paired iPhone inbox. Reuse solicitud_id on retries."""
    return portal.media(ruta, solicitud_id)


@server.tool()
def alfonsito_enviar(
    instruccion: str, solicitud_id: str, cuando: str | None = None, medio_id: str | None = None
) -> dict:
    """Agrega una tarea autorizada. Submit one requested task. Reuse solicitud_id (8–80 letters, digits, dash or underscore) on retries. Optional cuando is ISO 8601 with offset. Para publicar una imagen en Instagram, usá el medio_id de la carga. For an Instagram image post, provide the uploaded media ID."""
    return portal.queue(
        {
            "action": "add",
            "instructions": instruccion,
            "request_id": solicitud_id,
            "run_at": scheduled_epoch(cuando),
            **({"media_id": medio_id} if medio_id is not None else {}),
        }
    )


@server.tool()
def alfonsito_mover(id: int, vecino: int, direccion: Literal["up", "down"]) -> dict:
    """Sube o baja una tarea pendiente un puesto. Move a queued task past its adjacent neighbor from alfonsito_estado."""
    return portal.queue(
        {"action": "move", "id": id, "neighbor": vecino, "direction": direccion}
    )


@server.tool(annotations=ToolAnnotations(idempotentHint=True))
def alfonsito_controlar_tarea(
    id: Annotated[int, Field(strict=True, ge=1, le=2**63 - 1)],
    accion: Literal["pausar", "reanudar", "detener"],
) -> dict:
    """Pausa, reanuda o detiene la tarea solicitada por su ID de alfonsito_estado. Pause, resume or stop only the specified current task. Reuse the exact ID on retries."""
    operation = {"pausar": "pause", "reanudar": "resume", "detener": "stop"}[accion]
    return portal.queue({"action": operation, "id": id})


@server.tool()
def alfonsito_eliminar(id: int) -> dict:
    """Quita de la cola una tarea pendiente. Remove a waiting task when requested by the operator."""
    return portal.queue({"action": "remove", "id": id})


if __name__ == "__main__":
    if sys.argv[1:] == ["--login"]:
        configure_login()
    elif not sys.argv[1:]:
        server.run(transport="stdio")
    else:
        raise SystemExit("Uso / Usage: alfonsito.py [--login]")
