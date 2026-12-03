"""Private, verified action coordinates in the phone's normalized glass space."""

import hashlib
import json
import sqlite3
from collections.abc import Mapping
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from uuid import UUID, uuid4

from entity.common import paths

INSTAGRAM_NEW_POST = "instagram.new_post"
PROFILEGRAM_INPUT = "instagram.profilegram.compact_input.v1"
INSTAGRAM_FOLLOW = "instagram.profile.primary_follow.v1"
# Stored data may locate these pre-defined controls, never define a gesture.
_REGIONS = {
    INSTAGRAM_NEW_POST: {
        "instagram_dock": (0.04, 0.84, 0.96, 0.975),
        "new_post": (0.03, 0.08, 0.97, 0.86),
    },
    PROFILEGRAM_INPUT: {
        "field": (0.07, 0.175, 0.40, 0.25),
        "paste": (0.05, 0.20, 0.40, 0.32),
        "done": (0.53, 0.26, 0.91, 0.34),
    },
    INSTAGRAM_FOLLOW: {"follow": (0.08, 0.22, 0.87, 0.75)},
}
_FILE = "action-memory.sqlite3"


@dataclass(frozen=True)
class ActionMemory:
    name: str
    revision: str
    points: Mapping[str, tuple[float, float]]


@dataclass(frozen=True)
class ActionContext:
    directory: Path
    width: int
    height: int
    home_revision: str | None = None

    def device(self):
        device = [str(self.directory.parent), self.width, self.height]
        return device if self.home_revision is None else [*device, self.home_revision]


def action_context(directory: Path | None = None, *, name=None) -> ActionContext | None:
    # The active profile can be a symlink. Camera framing and GRBL millimetres
    # may both change while the same logical screen layout stays in place.
    try:
        directory = (directory or paths.calibration_dir()).resolve()
        bundle = json.loads((directory / "bundle.json").read_bytes())
        dimensions = bundle["screen_dimension"]
        width, height = dimensions["width"], dimensions["height"]
        if type(width) is int and type(height) is int and 0 < width < height:
            if name in (PROFILEGRAM_INPUT, INSTAGRAM_FOLLOW):
                from entity.entity.shortcut_memory import load_shortcut_memory

                home = load_shortcut_memory(directory)
                if home is None or not home.native_revision:
                    return None
                return ActionContext(directory, width, height, home.native_revision)
            return ActionContext(directory, width, height)
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        pass
    return None


def _points(name, values):
    regions = _REGIONS[name]
    if not isinstance(values, Mapping) or values.keys() != regions.keys():
        raise ValueError("incomplete action coordinates")
    validated = {}
    for label, (left, top, right, bottom) in regions.items():
        pair = values[label]
        if not isinstance(pair, (tuple, list)) or len(pair) != 2:
            raise ValueError("expected a coordinate pair")
        x, y = pair
        if not (
            type(x) in (float, int)
            and type(y) in (float, int)
            and left < x < right
            and top < y < bottom
        ):
            raise ValueError("coordinate outside its logical screen region")
        validated[label] = (x, y)
    if (
        name == INSTAGRAM_NEW_POST
        and validated["new_post"][1] >= validated["instagram_dock"][1]
    ):
        raise ValueError("the menu action must be above its Dock icon")
    if name == PROFILEGRAM_INPUT:
        field, paste, done = (validated[key] for key in ("field", "paste", "done"))
        if not (
            field[1] < paste[1] < done[1] - 0.012
            and 0.055 < done[1] - field[1] < 0.12
            and abs(field[0] - paste[0]) < 0.14
        ):
            raise ValueError("unexpected compact input sheet geometry")
    return validated


def _connect(directory, mode):
    path = directory / _FILE
    return sqlite3.connect(f"{path.as_uri()}?mode={mode}", uri=True, timeout=1)


def load_action(
    name: str,
    directory: Path | None = None,
    *,
    expected_context: ActionContext | None = None,
) -> ActionMemory | None:
    """Return only a complete, validated map for the active portrait display."""
    try:
        context = action_context(directory, name=name)
        if context is None or (
            expected_context is not None and context != expected_context
        ):
            return None
        if name not in _REGIONS or not (context.directory / _FILE).is_file():
            return None
        with closing(_connect(context.directory, "ro")) as db:
            row = db.execute(
                "SELECT revision, payload, sha256 FROM actions WHERE name=? AND length(payload)<=4096",
                (name,),
            ).fetchone()
        if row is None:
            return None
        revision, raw, digest = row
        if not isinstance(revision, str) or UUID(revision).hex != revision:
            return None
        if not isinstance(raw, bytes) or hashlib.sha256(raw).hexdigest() != digest:
            return None
        payload = json.loads(raw)
        if (
            type(payload["schema"]) is not int
            or payload["schema"] != 1
            or payload["action"] != name
            or payload["revision"] != revision
            or payload["device"] != context.device()
        ):
            return None
        return ActionMemory(
            name, revision, MappingProxyType(_points(name, payload["points"]))
        )
    except (OSError, ValueError, TypeError, KeyError, RecursionError, sqlite3.Error):
        return None


def remember_action(
    name: str,
    points,
    directory: Path | None = None,
    *,
    expected_context: ActionContext | None = None,
    only_if_missing: bool = False,
) -> ActionMemory | None:
    """Record a successfully observed whole sequence in one transaction."""
    try:
        context = action_context(directory, name=name)
        if context is None or (
            expected_context is not None and context != expected_context
        ):
            return None
        directory = context.directory
        points = _points(name, points)
        revision = uuid4().hex
        payload = {
            "schema": 1,
            "action": name,
            "revision": revision,
            "device": context.device(),
            "points": points,
        }
        raw = json.dumps(payload, sort_keys=True, allow_nan=False).encode()
        path = directory / _FILE
        path.touch(mode=0o600, exist_ok=True)
        path.chmod(0o600)
        with closing(_connect(directory, "rw")) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS actions (
                name TEXT PRIMARY KEY, revision TEXT NOT NULL,
                payload BLOB NOT NULL, sha256 TEXT NOT NULL)""")
            conflict = "IGNORE" if only_if_missing else "REPLACE"
            written = db.execute(
                f"INSERT OR {conflict} INTO actions(name,revision,payload,sha256) VALUES(?,?,?,?)",
                (name, revision, raw, hashlib.sha256(raw).hexdigest()),
            )
            if not written.rowcount:
                return None
        return ActionMemory(name, revision, MappingProxyType(points))
    except (OSError, KeyError, TypeError, ValueError, RecursionError, sqlite3.Error):
        return None


def forget_action(memory: ActionMemory, directory: Path | None = None) -> bool:
    """Retire just the failed enrollment, preserving a concurrently relearned map."""
    try:
        directory = (directory or paths.calibration_dir()).resolve()
        with closing(_connect(directory, "rw")) as db, db:
            cursor = db.execute(
                "DELETE FROM actions WHERE name=? AND revision=?",
                (memory.name, memory.revision),
            )
            return cursor.rowcount == 1
    except (OSError, sqlite3.Error):
        return False
