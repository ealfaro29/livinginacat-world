"""Durable task order shared by MCP clients, the operator app and the MKS display."""

import asyncio
import json
import logging
import re
import sqlite3
import threading
import time
from concurrent.futures import Future
from contextlib import closing, contextmanager
from contextvars import ContextVar
from functools import wraps
from pathlib import Path

from mcp.server.mcpserver.exceptions import ToolError

from entity.entity.camera_activity import feed_call, recording_action, save_idle_image
from entity.entity.camera_feed import CameraFeed
from entity.entity.execution_control import TaskStopped, bind_execution
from entity.entity.instagram import (
    instagram_composer_language,
    instagram_profile_request,
)
from entity.entity.safari import safari_url
from entity.entity.social_search import social_search_request

log = logging.getLogger(__name__)


class QueueError(ValueError):
    def __init__(self, code, status=400):
        super().__init__(code)
        self.code = code
        self.status = status


NEXT = """SELECT id FROM tasks WHERE state='queued'
          AND (run_at IS NULL OR run_at <= unixepoch()) ORDER BY sort_rank,id LIMIT 1"""
CARD = "id,title,state"
DETAIL = CARD + ",instructions,run_at,finished_at,result"


class Tasks:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY, request_id TEXT NOT NULL UNIQUE, title TEXT NOT NULL,
                state TEXT NOT NULL DEFAULT 'queued' CHECK (
                    state IN ('queued','running','done','failed','cancelled','interrupted')
                ), finished_at INTEGER)""")
            db.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS one_running ON tasks(state) WHERE state='running'"
            )
            db.execute("""CREATE TABLE IF NOT EXISTS instagram_publications (
                task_id INTEGER PRIMARY KEY REFERENCES tasks(id), media_id TEXT NOT NULL,
                name TEXT NOT NULL, token TEXT NOT NULL, stage TEXT NOT NULL DEFAULT 'media_pending'
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS publication_media ON instagram_publications(media_id)")
            columns = {row["name"] for row in db.execute("PRAGMA table_info(tasks)")}
            for name, kind in (
                ("sort_rank", "INTEGER"),
                ("run_at", "INTEGER"),
                ("instructions", "TEXT"),
                ("result", "TEXT"),
                ("control", "TEXT NOT NULL DEFAULT 'running'"),
            ):
                if name not in columns:
                    db.execute(f"ALTER TABLE tasks ADD COLUMN {name} {kind}")
            db.execute("UPDATE tasks SET sort_rank=id WHERE sort_rank IS NULL")
            db.execute(
                "CREATE INDEX IF NOT EXISTS task_order ON tasks(state,sort_rank,id)"
            )
        path.chmod(0o600)
        self.lock = asyncio.Lock()
        self.action: str | None = None
        # The UI can request control while a physical operation holds self.lock.
        # Only admission and state transitions use this short, synchronous lock.
        self._control_lock = threading.RLock()
        self._control_change: Future[None] = Future()
        self._profile_shortcuts_started: int | None = None
        self._web_id = ContextVar("entity_web_task", default=None)
        self._closing_id = ContextVar("entity_closing_mcp_task", default=None)
        self._manual_closes: dict[int, asyncio.Task] = {}
        self._last_home: tuple[int, str] | None = None
        self.camera_feed = CameraFeed(path.with_name("camera-feed.sqlite3"))
        self._idle_entry: str | None = None
        self._idle_has_image = False

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        return db

    def recover(self):
        """Called after the rig server has obtained its exclusive process lock."""
        with closing(self._connect()) as db, db:
            cancelled = db.execute(
                """UPDATE tasks SET state='cancelled', result='@operator_stopped',
                   finished_at=unixepoch() WHERE state='running' AND control='stopping'"""
            ).rowcount
            interrupted = db.execute(
                "UPDATE tasks SET state='interrupted', finished_at=unixepoch() WHERE state='running'"
            ).rowcount
            # Queued requests may be cancelled without ever interrupting a rest.
            last_finished = db.execute(
                """SELECT max(finished_at) FROM tasks WHERE state IN ('done','failed','interrupted')
                   OR (state='cancelled' AND result='@operator_stopped')"""
            ).fetchone()[0]
        feed_call(self.camera_feed.recover)
        self._enter_idle(
            started_at=time.time() if cancelled or interrupted else last_finished
        )
        self._notify_control()

    def _enter_idle(self, *, started_at=None):
        self._last_home = None
        self._idle_entry = feed_call(
            self.camera_feed.ensure_idle, started_at=started_at
        )
        self._idle_has_image = bool(self._idle_entry) and (
            feed_call(self.camera_feed.latest_image_at, self._idle_entry) is not None
        )

    def _leave_idle(self):
        self._idle_entry = None
        self._idle_has_image = False
        feed_call(self.camera_feed.end_idle)

    async def update_idle_image(self, rig):
        entry = self._idle_entry
        if entry and not self._idle_has_image and not self.lock.locked() and rig.ready:
            saved = await asyncio.to_thread(
                feed_call, save_idle_image, self.camera_feed, entry, rig
            )
            if saved and self._idle_entry == entry:
                self._idle_has_image = True

    def enqueue(self, title: str, request_id: str) -> dict:
        title = " ".join(title.split())
        if not title or len(title) > 120 or not title.isprintable():
            raise ToolError("Use a task title of 1 to 120 printable characters.")
        if request_id.startswith("web:") or not re.fullmatch(
            r"[A-Za-z0-9._:-]{1,96}", request_id
        ):
            raise ToolError(
                "Use a stable MCP request_id of 1 to 96 printable identifier characters."
            )
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                f"SELECT {CARD} FROM tasks WHERE request_id=?", (request_id,)
            ).fetchone()
            if row is not None:
                if row["title"] != title:
                    raise ToolError("That request_id already belongs to another title.")
                return dict(row)
            task_id = self._insert(db, request_id, title)
            return {"id": task_id, "title": title, "state": "queued"}

    @staticmethod
    def _insert(db, request_id, title, instructions=None, run_at=None):
        task_id = db.execute(
            "INSERT INTO tasks(request_id,title,instructions,run_at) VALUES(?,?,?,?)",
            (request_id, title, instructions, run_at),
        ).lastrowid
        db.execute("UPDATE tasks SET sort_rank=? WHERE id=?", (task_id, task_id))
        return task_id

    def submit(self, instructions, key, run_at=None, *, publication=None):
        if (
            not isinstance(instructions, str)
            or not 1 <= len(instructions.strip()) <= 2000
        ):
            raise QueueError("invalid_task")
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", key):
            raise QueueError("invalid_key")
        if run_at is not None and (
            type(run_at) is not int or not 0 < run_at <= 253402300799
        ):
            raise QueueError("invalid_time")
        if publication is not None:
            from entity.entity.instagram_publication import publication_request

            if not isinstance(publication, dict) or set(publication) != {"id", "name", "token", "waiting"}:
                raise QueueError("invalid_publication")
            if (
                not isinstance(publication["id"], str)
                or not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", publication["id"])
                or not isinstance(publication["token"], str)
                or not re.fullmatch(r"[0-9a-f]{64}", publication["token"])
                or not isinstance(publication["name"], str)
                or not 1 <= len(publication["name"]) <= 180
                or not publication["name"].isprintable()
                or type(publication["waiting"]) is not bool
                or not publication_request(instructions)
            ):
                raise QueueError("invalid_publication")
        instructions = instructions.strip()
        if any(not c.isprintable() and c not in "\t\r\n" for c in instructions):
            raise QueueError("invalid_task")
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT id,instructions,run_at FROM tasks WHERE request_id=?",
                ("web:" + key,),
            ).fetchone()
            if row:
                binding = db.execute(
                    "SELECT media_id,token FROM instagram_publications WHERE task_id=?", (row["id"],)
                ).fetchone()
                identity = (publication["id"], publication["token"]) if publication else None
                if (tuple(binding) if binding else None) != identity:
                    raise QueueError("request_conflict", 409)
                if row["instructions"] != instructions or row["run_at"] != run_at:
                    raise QueueError("request_conflict", 409)
                return row["id"]
            if run_at is not None and run_at <= int(time.time()):
                raise QueueError("past_time")
            if publication:
                if not publication["waiting"]:
                    raise QueueError("publication_media_unavailable", 409)
                reserved = db.execute(
                    """SELECT 1 FROM instagram_publications p JOIN tasks t ON t.id=p.task_id
                       WHERE p.media_id=? AND (t.state IN ('queued','running')
                       OR p.stage IN ('share_attempted','published','cleaning','cleaned')) LIMIT 1""",
                    (publication["id"],),
                ).fetchone()
                if reserved:
                    raise QueueError("publication_media_reserved", 409)
            task_id = self._insert(
                db,
                "web:" + key,
                " ".join(instructions.split())[:120],
                instructions,
                run_at,
            )
            if publication:
                db.execute(
                    "INSERT INTO instagram_publications(task_id,media_id,name,token) VALUES(?,?,?,?)",
                    (task_id, publication["id"], publication["name"], publication["token"]),
                )
        log.info(
            "task.accepted id=%d",
            task_id,
            extra={"event": "task.accepted", "task_id": task_id},
        )
        return task_id

    def move(self, task_id, neighbor, direction):
        if (
            type(task_id) is not int
            or type(neighbor) is not int
            or task_id == neighbor
            or direction not in ("up", "down")
        ):
            raise QueueError("invalid_move")
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute(
                "SELECT id,sort_rank FROM tasks WHERE state='queued' ORDER BY sort_rank,id"
            ).fetchall()
            indexes = {row["id"]: idx for idx, row in enumerate(rows)}
            if task_id not in indexes or neighbor not in indexes:
                raise QueueError("queue_changed", 409)
            a, b = indexes[task_id], indexes[neighbor]
            if abs(a - b) != 1:
                raise QueueError("queue_changed", 409)
            if (direction == "up" and a < b) or (direction == "down" and a > b):
                return
            db.executemany(
                "UPDATE tasks SET sort_rank=? WHERE id=?",
                [(rows[b]["sort_rank"], task_id), (rows[a]["sort_rank"], neighbor)],
            )

    def remove_waiting(self, task_id):
        if type(task_id) is not int:
            raise QueueError("invalid_task")
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT state FROM tasks WHERE id=?", (task_id,)
            ).fetchone()
            if row and row["state"] == "cancelled":
                return
            if not row or row["state"] != "queued":
                raise QueueError("queue_changed", 409)
            db.execute(
                "UPDATE tasks SET state='cancelled', finished_at=unixepoch() WHERE id=?",
                (task_id,),
            )

    def _notify_control(self):
        with self._control_lock:
            old, self._control_change = self._control_change, Future()
        old.set_result(None)

    def control_state(self, task_id):
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT control FROM tasks WHERE id=? AND state='running'", (task_id,)
            ).fetchone()
        return row["control"] if row else "stopping"

    async def wait_control_change(self, task_id, previous):
        while True:
            # Subscribe before reading the row. A change between these two
            # operations either resolves this signal or appears in the read.
            signal = self._control_change
            state = self.control_state(task_id)
            if state != previous or state == "stopping":
                return state
            await asyncio.shield(asyncio.wrap_future(signal))

    async def checkpoint(self, task_id):
        state = self.control_state(task_id)
        while state in ("pausing", "paused"):
            state = await self.wait_control_change(task_id, state)
        if state != "running":
            raise TaskStopped("This task has stopped.")

    async def before_gesture(self, task_id):
        """The current tool reached a safe boundary inside a compound operation."""
        state = self.control_state(task_id)
        if state == "running":
            return
        if state == "pausing":
            with self._control_lock, closing(self._connect()) as db, db:
                paused = db.execute(
                    """UPDATE tasks SET control='paused'
                       WHERE id=? AND state='running' AND control='pausing'""",
                    (task_id,),
                ).rowcount
            if paused:
                self._notify_control()
        await self.checkpoint(task_id)

    @staticmethod
    def _cancel_current(db, task_id):
        db.execute(
            """UPDATE tasks SET state='cancelled',control='stopping',result='@operator_stopped',
               finished_at=unixepoch() WHERE id=? AND state='running'""",
            (task_id,),
        )

    def control(self, task_id, action):
        if (
            type(task_id) is not int
            or not 0 < task_id <= 2**63 - 1
            or action not in ("pause", "resume", "stop")
        ):
            raise QueueError("invalid_task")
        with self._control_lock:
            with closing(self._connect()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute(
                    "SELECT state,control,result FROM tasks WHERE id=?", (task_id,)
                ).fetchone()
                if (
                    row
                    and action == "stop"
                    and row["state"] == "cancelled"
                    and row["result"] == "@operator_stopped"
                ):
                    return
                if not row or row["state"] != "running":
                    raise QueueError("queue_changed", 409)
                if row["control"] == "stopping" and action != "stop":
                    raise QueueError("queue_changed", 409)
                if action == "pause" and row["control"] in ("pausing", "paused"):
                    return
                stopped = action == "stop" and self.action is None
                if stopped:
                    self._cancel_current(db, task_id)
                else:
                    desired = {
                        "pause": "pausing" if self.action is not None else "paused",
                        "resume": "running",
                        "stop": "stopping",
                    }[action]
                    if desired == row["control"]:
                        return
                    db.execute(
                        "UPDATE tasks SET control=? WHERE id=?", (desired, task_id)
                    )
            if stopped:
                self._enter_idle()
            self._notify_control()

    def _release_action(self, task_id):
        with self._control_lock:
            self.action = None
            with closing(self._connect()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute(
                    "SELECT control FROM tasks WHERE id=? AND state='running'",
                    (task_id,),
                ).fetchone()
                if not row or row["control"] == "running":
                    return
                stopped = row["control"] == "stopping"
                if stopped:
                    self._cancel_current(db, task_id)
                else:
                    db.execute(
                        "UPDATE tasks SET control='paused' WHERE id=?", (task_id,)
                    )
            if stopped:
                self._enter_idle()
            self._notify_control()

    def claim_due(self):
        eligible = f"""SELECT {DETAIL} FROM tasks WHERE instructions IS NOT NULL
                     AND id=({NEXT}) AND NOT EXISTS(SELECT 1 FROM tasks WHERE state='running')"""
        with closing(self._connect()) as db, db:
            if not db.execute(eligible).fetchone():
                return None
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(eligible).fetchone()
            if not row:
                return None
            db.execute("UPDATE tasks SET state='running' WHERE id=?", (row["id"],))
        self._leave_idle()
        return dict(row) | {"state": "running"}

    @contextmanager
    def executing_web(self, task_id):
        token = self._web_id.set(task_id)
        try:
            yield
        finally:
            self._web_id.reset(token)

    async def start(self, task_id: int) -> dict:
        async with self.lock:
            with closing(self._connect()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute(
                    f"SELECT {CARD},instructions FROM tasks WHERE id=?", (task_id,)
                ).fetchone()
                if row and row["instructions"] is not None:
                    raise ToolError("The app executes this request.")
                if row and row["state"] == "running":
                    return {k: row[k] for k in ("id", "title", "state")}
                if not row or row["state"] != "queued":
                    raise ToolError("This task is not waiting.")
                if db.execute("SELECT 1 FROM tasks WHERE state='running'").fetchone():
                    raise ToolError("Finish the current task first.")
                next_row = db.execute(NEXT).fetchone()
                if not next_row or next_row["id"] != task_id:
                    raise ToolError("Start the first task in the queue.")
                db.execute("UPDATE tasks SET state='running' WHERE id=?", (task_id,))
            self._leave_idle()
            return {"id": task_id, "title": row["title"], "state": "running"}

    async def finish_manual(self, task_id, outcome, verify_destination):
        """Keep an active MCP task exclusive through verification of its final screen."""
        work = self._manual_closes.get(task_id)
        if work is not None:
            if outcome == "cancelled" and self.control_state(task_id) != "stopping":
                self.control(task_id, "stop")
            return await asyncio.shield(work)

        with closing(self._connect()) as db:
            row = db.execute(
                f"SELECT {CARD},instructions,control FROM tasks WHERE id=?", (task_id,)
            ).fetchone()
        if not row or row["instructions"] is not None:
            return await self.finish(task_id, outcome)
        if row["state"] in ("done", "failed", "cancelled"):
            return {k: row[k] for k in ("id", "title", "state")}
        if row["state"] != "running" or outcome not in ("done", "failed"):
            if outcome == "cancelled" and row["state"] == "running":
                self.control(task_id, "stop")
            return await self.finish(task_id, outcome)
        if row["control"] in ("pausing", "paused"):
            raise ToolError("This task is paused. Resume it before finishing.")

        work = asyncio.create_task(
            self._close_manual(task_id, outcome, row["title"], verify_destination)
        )
        self._manual_closes[task_id] = work

        def finished(job):
            self._manual_closes.pop(task_id, None)
            if not job.cancelled():
                job.exception()

        work.add_done_callback(finished)
        # A disconnected client may retry. Keep its single close worker alive.
        return await asyncio.shield(work)

    async def _close_manual(self, task_id, outcome, title, verify_destination):
        token = self._closing_id.set(task_id)
        try:
            # Drain the last admitted tool. The close worker owns new tool calls
            # for this ID until the queue has the verified terminal outcome.
            try:
                async with self.lock:
                    await self.checkpoint(task_id)
                outcome, result = await verify_destination(outcome, title)
            except TaskStopped:
                outcome, result = "cancelled", "@operator_stopped"
            return await self.finish(task_id, outcome, result)
        finally:
            self._closing_id.reset(token)

    async def finish(self, task_id: int, outcome: str, result=None) -> dict:
        if outcome not in {"done", "failed", "cancelled"} and not (
            outcome == "interrupted" and self._web_id.get() == task_id
        ):
            raise ToolError("Use done, failed or cancelled.")
        while True:
            async with self.lock:
                with closing(self._connect()) as db, db:
                    db.execute("BEGIN IMMEDIATE")
                    row = db.execute(
                        f"SELECT {CARD},instructions,control,result FROM tasks WHERE id=?",
                        (task_id,),
                    ).fetchone()
                    if not row:
                        raise ToolError("Unknown task.")
                    if (
                        row["instructions"] is not None
                        and self._web_id.get() != task_id
                    ):
                        raise ToolError("The app owns this request.")
                    if (
                        row["state"] == "cancelled"
                        and row["result"] == "@operator_stopped"
                    ):
                        return {
                            "id": task_id,
                            "title": row["title"],
                            "state": "cancelled",
                        }
                    wait = (
                        row["state"] == "running"
                        and row["control"] in ("pausing", "paused")
                        and outcome in ("done", "failed")
                    )
                    if (
                        wait
                        and row["instructions"] is None
                        and self._closing_id.get() != task_id
                    ):
                        raise ToolError(
                            "This task is paused. Resume it before finishing."
                        )
                    if not wait and row["state"] != outcome:
                        if row["state"] != "running" and not (
                            outcome == "cancelled" and row["state"] == "queued"
                        ):
                            raise ToolError(
                                "Only running tasks can finish. Waiting tasks can be cancelled."
                            )
                        if row["control"] == "stopping":
                            outcome, result = "cancelled", "@operator_stopped"
                        db.execute(
                            "UPDATE tasks SET state=?,result=?,finished_at=unixepoch() WHERE id=?",
                            (outcome, result, task_id),
                        )
                if not wait:
                    if row["state"] == "running":
                        self._enter_idle()
                        self._notify_control()
                    return {"id": task_id, "title": row["title"], "state": outcome}
            await self.wait_control_change(task_id, row["control"])

    def publication(self, task_id):
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT media_id,name,stage FROM instagram_publications WHERE task_id=?", (task_id,)
            ).fetchone()
        return dict(row) if row else None

    def publication_reference(self, task_id):
        with closing(self._connect()) as db:
            row = db.execute(
                """SELECT media_id,token FROM instagram_publications p JOIN tasks t ON t.id=p.task_id
                   WHERE task_id=? AND t.state='running'""", (task_id,)
            ).fetchone()
        if row is None:
            raise QueueError("publication_media_unavailable", 409)
        return row["media_id"], row["token"]

    def advance_publication(self, task_id, expected, new):
        stages = {"media_pending": "media_saved", "media_saved": "share_attempted",
                  "share_attempted": "published", "published": "cleaning", "cleaning": "cleaned"}
        if expected not in stages or stages[expected] != new:
            raise ValueError("Invalid publication transition")
        with closing(self._connect()) as db, db:
            return db.execute(
                """UPDATE instagram_publications SET stage=? WHERE task_id=? AND stage=?
                   AND EXISTS(SELECT 1 FROM tasks WHERE id=? AND state='running'
                              AND (control='running' OR ?))""",
                # An acknowledgement already obtained is still evidence if the operator
                # pauses during I/O. A new Share or Delete requires active control.
                (new, task_id, expected, task_id, new in {"media_saved", "published", "cleaned"}),
            ).rowcount == 1

    def shortcut_task_id(self) -> int:
        """Check ownership of the running manual or web request for a clipboard tool."""
        row = self._active_task()
        if row is None or row["control"] != "running":
            raise ToolError("The shortcut requires a running task.")
        return row["id"]

    def profile_shortcuts_control(self, username: str, *, reserve=None):
        """Bind both Home contacts to this exact profile request and control epoch."""
        with self._control_lock:
            row = self._active_task()
            if row is None or row["control"] != "running":
                return None
            if self._profile_shortcuts_started == row["id"]:
                raise ToolError("The Clipboard/ProfileGram sequence already started for this task.")
            profile = instagram_profile_request(row["instructions"] or row["title"])
            if not profile or profile.username != username:
                return None
            if reserve is not None:
                if reserve is not self._control_change:
                    return None
                self._profile_shortcuts_started = row["id"]
            return row["id"], self._control_change

    def instagram_composer_control(self) -> Future[None] | None:
        """Capture the control-change signal for the dispatcher's current New post request."""
        with self._control_lock:
            row = self._active_task()
            if (
                row is not None
                and row["control"] == "running"
                and instagram_composer_language(row["instructions"])
            ):
                return self._control_change
        return None

    def shortcut_clipboard_term(self, task_id: int) -> str | None:
        action = self.phone_action(shortcut_task_id=task_id)
        if action is None:
            return None
        return action.get("username") or action.get("query")

    def phone_action(self, *, shortcut_task_id: int | None = None) -> dict | None:
        """Expose just the shortcut argument of the currently runnable phone task."""
        with closing(self._connect()) as db:
            row = db.execute(
                """SELECT t.id, t.title, t.instructions, p.media_id, p.stage FROM tasks t
                   LEFT JOIN instagram_publications p ON p.task_id=t.id
                   WHERE t.state='running' AND t.control='running'"""
            ).fetchone()
        if row is None or (shortcut_task_id is not None and row["id"] != shortcut_task_id):
            return None
        if row["stage"]:
            if row["stage"] == "media_pending":
                return {"id": row["id"], "kind": "publish_media", "media_id": row["media_id"]}
            if row["stage"] in {"published", "cleaning"}:
                return {"id": row["id"], "kind": "clean_photos"}
            return None
        instructions = row["instructions"]
        if instructions is None and shortcut_task_id is not None:
            instructions = row["title"]
        if search := social_search_request(instructions):
            argument = (
                {"source": "clipboard"}
                if search.query is None
                else {"query": search.query}
            )
            return {"id": row["id"], "kind": search.kind, **argument}
        if profile := instagram_profile_request(instructions):
            return {
                "id": row["id"],
                "kind": "instagram_profile",
                "username": profile.username,
            }
        if url := safari_url(instructions):
            return {"id": row["id"], "kind": "safari", "url": url}
        return None

    def snapshot(self, *, operator=False) -> dict:
        fields = (
            DETAIL + ",(SELECT stage FROM instagram_publications WHERE task_id=tasks.id) AS publication_stage"
            if operator else CARD + ",run_at"
        )

        def card(row):
            value = dict(row)
            if value.get("publication_stage") is None:
                value.pop("publication_stage", None)
            if value["state"] != "running":
                value.pop("control", None)
            if not operator and value.get("run_at") is None:
                value.pop("run_at", None)
            return value

        with closing(self._connect()) as db:
            db.execute("BEGIN")
            rows = db.execute(
                f"SELECT {fields},control FROM tasks WHERE state IN ('queued','running') ORDER BY sort_rank,id"
            ).fetchall()
            last = db.execute(
                f"SELECT {fields} FROM tasks WHERE finished_at IS NOT NULL ORDER BY finished_at DESC,id DESC LIMIT 1"
            ).fetchone()
        return {
            "current": next(
                (card(row) for row in rows if row["state"] == "running"), None
            ),
            "queue": [card(row) for row in rows if row["state"] == "queued"],
            "last": card(last) if last else None,
            "action": self.action,
        }

    def home_status(self, task_id):
        if self._last_home and self._last_home[0] == task_id:
            return self._last_home[1]
        return None

    def observe_only_closing_home(self, task_id):
        """Keep task closure passive after an uncertain contact or native recovery."""
        if self.home_status(task_id) != "unsafe":
            self._last_home = (task_id, "attempted")

    def _note_phone_result(self, task_id, name, result):
        if name == "peek":
            return
        status = None
        if name == "entity_replay_instagram_post":
            if (
                isinstance(result, dict)
                and result.get("status") == "unavailable"
                and result.get("moved") is False
            ):
                return
            if not (
                isinstance(result, dict)
                and result.get("status") == "executed"
                and result.get("moved") is True
            ):
                status = "unsafe"
        elif name == "entity_replay_profilegram":
            # Like gesture tools this reply can also include an image and OCR.
            try:
                receipt = json.loads(result[0])
            except (ValueError, TypeError, IndexError, KeyError):
                receipt = None
            if isinstance(receipt, dict) and receipt.get("moved") is False:
                return
            if not (isinstance(receipt, dict) and receipt.get("moved") is True and receipt.get("status") == "submitted"):
                status = "unsafe"
        elif name == "entity_open_profile_shortcuts":
            if isinstance(result, dict) and result.get("moved") is False:
                return
            if not isinstance(result, dict) or result.get("status") not in {"opened", "clipboard_ready"}:
                status = "unsafe"
        elif name in (
            "entity_home_fast",
            "entity_open_photos_fast",
            "entity_tap_home_shortcut",
        ):
            if not isinstance(result, dict) or type(result.get("moved")) is not bool:
                status = "unsafe"
            elif result.get("status") == ("tapped" if name == "entity_tap_home_shortcut" else "done"):
                status = "confirmed" if name == "entity_home_fast" else None
            elif not result["moved"]:
                return
            else:
                status = "attempted" if name == "entity_home_fast" else "unsafe"
        elif name == "home_screen":
            status = "attempted"
        elif name == "sequence":
            text = result[0] if isinstance(result, list) and result else result
            if isinstance(text, str) and re.search(r"(?m)^\d+ \S+ FAIL \(", text):
                status = "unsafe"
        self._last_home = (task_id, status) if status else None

    def track(self, fn):
        async def execute(task_id, args, kwargs):
            while True:
                async with self.lock:
                    with self._control_lock:
                        task = self._active_task()
                        if task is None or task["id"] != task_id:
                            raise ToolError(
                                "The task changed before this action could start."
                            )
                        if task["control"] == "running":
                            self.action = fn.__name__
                        elif (
                            task["instructions"] is None
                            and self._closing_id.get() != task_id
                        ):
                            raise ToolError("This task is paused or stopping.")
                    if task["control"] == "running":
                        try:
                            async with recording_action(
                                self.camera_feed, task, self.action
                            ):
                                with bind_execution(self, task_id):
                                    try:
                                        result = await fn(*args, **kwargs)
                                    except Exception:
                                        if self.action != "peek":
                                            self._last_home = (task_id, "unsafe")
                                        raise
                                    self._note_phone_result(
                                        task_id, self.action, result
                                    )
                                    return result
                        finally:
                            self._release_action(task_id)
                # Release the rig before waiting. A resumption still has to pass
                # the same exact-ID admission check before the tool takes effect.
                await self.checkpoint(task_id)

        @wraps(fn)
        async def tracked(*args, **kwargs):
            task = self._active_task()
            if task is None:
                raise ToolError(
                    "Entity is idle. Start an operator-requested task before using the rig."
                )
            if self.lock.locked():
                raise ToolError("Another action is in progress. Wait for it to finish.")
            work = asyncio.create_task(execute(task["id"], args, kwargs))
            try:
                return await asyncio.shield(work)
            except asyncio.CancelledError:
                # The hardware call may be in a worker thread after its client disconnects.
                # Keep the rig lock until it returns, and consume its eventual exception.
                work.add_done_callback(
                    lambda task: None if task.cancelled() else task.exception()
                )
                raise

        return tracked

    def is_running_request(self, task_id: int, request_id: str) -> bool:
        with closing(self._connect()) as db:
            return (
                db.execute(
                    "SELECT 1 FROM tasks WHERE id=? AND request_id=? AND state='running'",
                    (task_id, request_id),
                ).fetchone()
                is not None
            )

    def _active_task(self):
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT id,title,instructions,control FROM tasks WHERE state='running'"
            ).fetchone()
        closing_id = self._closing_id.get()
        if closing_id is not None and (row is None or row["id"] != closing_id):
            return None
        if row and row["id"] in self._manual_closes and closing_id != row["id"]:
            raise ToolError("This task is returning to Home. Wait for it to finish.")
        web_id = self._web_id.get()
        if row and (
            (row["instructions"] is None and web_id is None)
            or (row["instructions"] is not None and web_id == row["id"])
        ):
            return row
        return None
