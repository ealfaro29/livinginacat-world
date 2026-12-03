"""Private, paginated record of the camera observations used by Entity."""

import asyncio
import base64
import hashlib
import math
import sqlite3
import struct
import time
import uuid
from contextlib import closing, contextmanager
from pathlib import Path

from starlette.responses import JSONResponse, Response

FEED_PATH = "/entity/api/camera/feed"
PAGE_SIZE = 60
MAX_JPEG_BYTES = 768 * 1024
PRIVATE = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}
OBSERVATIONS = """SELECT o.seq, o.id, p.id AS action_id, p.kind, p.task_id, p.task_title,
    p.action, p.started_at, p.ended_at, o.captured_at
    FROM observations o JOIN periods p ON p.id=o.period_id"""
CURSOR = struct.Struct(">dq")


def _decode_cursor(token):
    if len(token) != 22:
        raise ValueError("invalid_cursor")
    raw = base64.b64decode(token + "==", altchars=b"-_", validate=True)
    stamp, seq = CURSOR.unpack(raw)
    if not math.isfinite(stamp) or seq < 1:
        raise ValueError("invalid_cursor")
    return stamp, seq


class CameraFeed:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.touch(mode=0o600, exist_ok=True)
        path.chmod(0o600)
        with self._write() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS periods (
                id TEXT PRIMARY KEY, kind TEXT NOT NULL, task_id INTEGER,
                task_title TEXT NOT NULL, action TEXT NOT NULL,
                started_at REAL NOT NULL, ended_at REAL)""")
            db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS active_idle ON periods(kind)
                WHERE kind='idle' AND ended_at IS NULL""")
            # The original database deduplicated every identical JPEG in an
            # action, including separately photographed steady screens. Keep its
            # existing public IDs, timestamps, and idle interval during upgrade.
            version = db.execute("PRAGMA user_version").fetchone()[0]
            legacy = (
                version == 0
                and db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='observations'"
                ).fetchone()
                is not None
            )
            if legacy:
                db.execute("ALTER TABLE observations RENAME TO legacy_observations")
            # Each period starts with a visible placeholder. Its first JPEG fills
            # that row, preserving the ID the operator has already seen.
            db.execute("""CREATE TABLE IF NOT EXISTS observations (
                seq INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL,
                period_id TEXT NOT NULL REFERENCES periods(id) ON DELETE CASCADE,
                captured_at REAL, digest BLOB, jpeg BLOB,
                UNIQUE(period_id, captured_at, digest))""")
            if legacy:
                db.execute("""INSERT INTO observations(seq,id,period_id,captured_at,digest,jpeg)
                    SELECT seq,id,period_id,captured_at,digest,jpeg FROM legacy_observations""")
                db.execute("DROP TABLE legacy_observations")
            if version == 0:
                db.execute("PRAGMA user_version=1")
            db.execute("""CREATE INDEX IF NOT EXISTS camera_feed_timeline
                ON observations(captured_at DESC,seq DESC) WHERE captured_at IS NOT NULL""")

    def _connect(self, *, readonly=False):
        mode = "ro" if readonly else "rw"
        db = sqlite3.connect(
            f"{self.path.absolute().as_uri()}?mode={mode}", uri=True, timeout=5
        )
        db.row_factory = sqlite3.Row
        return db

    @contextmanager
    def _write(self):
        with closing(self._connect()) as db, db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA secure_delete=ON")
            db.execute("BEGIN IMMEDIATE")
            yield db

    def _start(self, db, kind, stamp, title="", action="", task_id=None):
        entry_id = uuid.uuid4().hex
        db.execute(
            """INSERT INTO periods(id,kind,started_at,task_title,action,task_id)
               VALUES(?,?,?,?,?,?)""",
            (entry_id, kind, stamp, title, action, task_id),
        )
        db.execute(
            "INSERT INTO observations(id,period_id) VALUES(?,?)", (entry_id, entry_id)
        )
        return entry_id

    def start_action(self, task_title, action, *, task_id=None, started_at=None) -> str:
        stamp = time.time() if started_at is None else started_at
        with self._write() as db:
            self._end_idle(db, stamp)
            return self._start(db, "action", stamp, task_title, action, task_id)

    def finish_action(self, entry_id, *, ended_at=None):
        with self._write() as db:
            db.execute(
                """UPDATE periods SET ended_at=max(started_at,?)
                   WHERE id=? AND kind='action' AND ended_at IS NULL""",
                (time.time() if ended_at is None else ended_at, entry_id),
            )

    def recover(self, *, ended_at=None):
        """The server process lock is held. Preserve an uninterrupted idle period."""
        with self._write() as db:
            db.execute(
                """UPDATE periods SET ended_at=max(started_at,?)
                   WHERE kind='action' AND ended_at IS NULL""",
                (time.time() if ended_at is None else ended_at,),
            )

    def ensure_idle(self, *, started_at=None) -> str:
        with self._write() as db:
            row = db.execute(
                "SELECT id FROM periods WHERE kind='idle' AND ended_at IS NULL"
            ).fetchone()
            if row is not None:
                return row["id"]
            return self._start(
                db, "idle", time.time() if started_at is None else started_at
            )

    @staticmethod
    def _end_idle(db, stamp):
        db.execute(
            """UPDATE periods SET ended_at=max(started_at,?)
               WHERE kind='idle' AND ended_at IS NULL""",
            (stamp,),
        )

    def end_idle(self, *, ended_at=None):
        with self._write() as db:
            self._end_idle(db, time.time() if ended_at is None else ended_at)

    def latest_image_at(self, entry_id) -> float | None:
        with closing(self._connect(readonly=True)) as db:
            return db.execute(
                "SELECT max(captured_at) FROM observations WHERE period_id=?",
                (entry_id,),
            ).fetchone()[0]

    def set_image(self, entry_id, jpeg: bytes, *, captured_at=None) -> bool:
        """Save an observed JPEG under its original action, even if received late."""
        if (
            not jpeg
            or len(jpeg) > MAX_JPEG_BYTES
            or not jpeg.startswith(b"\xff\xd8")
            or not jpeg.endswith(b"\xff\xd9")
        ):
            return False
        stamp = time.time() if captured_at is None else captured_at
        digest = hashlib.sha256(jpeg).digest()
        with self._write() as db:
            period = db.execute(
                "SELECT kind,started_at,ended_at FROM periods WHERE id=?", (entry_id,)
            ).fetchone()
            if period is None or (
                period["ended_at"] is not None and stamp > period["ended_at"]
            ):
                return False
            first = db.execute(
                "SELECT captured_at FROM observations WHERE id=?", (entry_id,)
            ).fetchone()
            placeholder = first is not None and first["captured_at"] is None
            if period["kind"] == "idle" and (
                not placeholder or stamp < period["started_at"]
            ):
                return False
            if placeholder:
                db.execute(
                    "UPDATE observations SET captured_at=?,digest=?,jpeg=? WHERE id=?",
                    (stamp, digest, jpeg, entry_id),
                )
            else:
                added = db.execute(
                    """INSERT INTO observations(id,period_id,captured_at,digest,jpeg)
                       VALUES(?,?,?,?,?) ON CONFLICT(period_id,captured_at,digest) DO NOTHING""",
                    (uuid.uuid4().hex, entry_id, stamp, digest, jpeg),
                )
                if not added.rowcount:
                    return False
        return True

    def snapshot(self, before: str | None = None):
        # A captured JPEG's timestamp and sequence never change. Rows arriving
        # above this boundary cannot shift the next page, even on timestamp ties.
        where = "WHERE o.captured_at IS NOT NULL"
        key = ()
        if before is not None:
            key = _decode_cursor(before)
            where += " AND (o.captured_at,o.seq) < (?,?)"
        with closing(self._connect(readonly=True)) as db:
            db.execute("BEGIN")
            rows = db.execute(
                f"{OBSERVATIONS} {where} ORDER BY o.captured_at DESC,o.seq DESC LIMIT ?",
                (*key, PAGE_SIZE + 1),
            ).fetchall()
            next_before = None
            if len(rows) > PAGE_SIZE:
                rows.pop()
                last = rows[-1]
                raw = CURSOR.pack(last["captured_at"], last["seq"])
                next_before = base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
            if before is None:
                idle = db.execute(
                    f"{OBSERVATIONS} WHERE p.kind='idle' AND p.ended_at IS NULL AND o.captured_at IS NULL"
                ).fetchone()
                if idle is not None:
                    rows.append(idle)
                    rows.sort(
                        key=lambda r: (
                            r["started_at"]
                            if r["captured_at"] is None
                            else r["captured_at"],
                            r["seq"],
                        ),
                        reverse=True,
                    )
        entries = []
        for row in rows:
            entry = dict(row)
            del entry["seq"]
            entry["image_url"] = (
                f"{FEED_PATH}/{row['id']}.jpg"
                if row["captured_at"] is not None
                else None
            )
            entries.append(entry)
        return {"entries": entries, "now": time.time(), "next_before": next_before}

    def final_action_image(self, task_id: int, captured_at: float) -> bytes | None:
        """Return only the exact last acquisition of this task's last finished action."""
        with closing(self._connect(readonly=True)) as db:
            row = db.execute(
                """SELECT captured_at,jpeg FROM observations WHERE period_id=(
                       SELECT id FROM periods WHERE task_id=? AND kind='action' AND ended_at IS NOT NULL
                       ORDER BY started_at DESC,rowid DESC LIMIT 1
                   ) ORDER BY captured_at DESC,seq DESC LIMIT 1""",
                (task_id,),
            ).fetchone()
        return row["jpeg"] if row and row["captured_at"] == captured_at else None

    def image(self, image_id) -> bytes | None:
        with closing(self._connect(readonly=True)) as db:
            row = db.execute(
                "SELECT jpeg FROM observations WHERE id=?", (image_id,)
            ).fetchone()
            return row["jpeg"] if row is not None else None


def register(mcp, feed: CameraFeed):
    @mcp.custom_route(FEED_PATH, methods=["GET"])
    async def camera_feed(request):
        try:
            listing = await asyncio.to_thread(
                feed.snapshot, request.query_params.get("before")
            )
        except (ValueError, struct.error):
            return JSONResponse(
                {"error": "invalid_cursor"}, status_code=400, headers=PRIVATE
            )
        return JSONResponse(listing, headers=PRIVATE)

    @mcp.custom_route(FEED_PATH + "/{image_id}.jpg", methods=["GET"])
    async def camera_feed_image(request):
        jpeg = await asyncio.to_thread(feed.image, request.path_params["image_id"])
        if jpeg is None:
            return Response(status_code=404, headers=PRIVATE)
        return Response(jpeg, media_type="image/jpeg", headers=PRIVATE)
