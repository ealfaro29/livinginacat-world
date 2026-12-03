"""A one-use receipt for an unattended restart of the calibrated rig."""

import hashlib
import json
import sqlite3
from contextlib import closing

from entity.core.calibration.transforms import PARK_PCT


def signature(cal, port):
    # Resolution can be renegotiated on reconnect. try_resume separately
    # verifies the new aspect ratio before this proof is used.
    profile = cal.to_dict()
    profile.pop("cam_size")
    # The optional projective lens correction changes only optical samples.
    # The original camera affine and the entire physical mapping still bind the receipt.
    profile.pop("camera_projection", None)
    data = [profile, PARK_PCT, str(port)]
    return hashlib.sha256(
        json.dumps(data, allow_nan=False, sort_keys=True).encode()
    ).hexdigest()


def take(path):
    try:
        path.stat()
    except FileNotFoundError:
        return None
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA synchronous=EXTRA")
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS parked (proof TEXT NOT NULL)")
        row = db.execute("SELECT proof FROM parked").fetchone()
        db.execute("DELETE FROM parked")
    return row[0] if row else None


def record(path, proof):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.touch(mode=0o600, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA synchronous=EXTRA")
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS parked (proof TEXT NOT NULL)")
        db.execute("DELETE FROM parked")
        db.execute("INSERT INTO parked VALUES(?)", (proof,))
