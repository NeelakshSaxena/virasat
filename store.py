"""The vault: one SQLite file and the original recordings, scans and photos beside it."""

import json
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path

from fastapi import HTTPException, UploadFile

VAULT = Path(__file__).resolve().parent / "data" / "vault"
AUDIO_TYPES = {".wav", ".mp3", ".m4a", ".ogg", ".webm", ".flac", ".aac", ".opus"}
MAX_AUDIO_BYTES = 25 * 1024 * 1024


@contextmanager
def database():
    """An open database that commits on success and always closes."""
    VAULT.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(VAULT / "virasat.db")
    db.row_factory = sqlite3.Row
    try:
        _prepare(db)
        with db:
            yield db
    finally:
        db.close()


def _prepare(db):
    db.execute(
        "CREATE TABLE IF NOT EXISTS memory (id TEXT PRIMARY KEY, created TEXT, teller TEXT, language TEXT,"
        " text TEXT, english TEXT, turns TEXT, file TEXT, private INTEGER, private_score REAL,"
        " kind TEXT NOT NULL DEFAULT 'story', edited INTEGER NOT NULL DEFAULT 0, credit TEXT NOT NULL DEFAULT '')"
    )
    columns = {r["name"] for r in db.execute("PRAGMA table_info(memory)")}
    if "audio" in columns:  # vaults made before letters and photos existed
        db.execute("ALTER TABLE memory RENAME COLUMN audio TO file")
    if "kind" not in columns:
        db.execute("ALTER TABLE memory ADD COLUMN kind TEXT NOT NULL DEFAULT 'story'")
    if "edited" not in columns:
        db.execute("ALTER TABLE memory ADD COLUMN edited INTEGER NOT NULL DEFAULT 0")
    if "credit" not in columns:
        db.execute("ALTER TABLE memory ADD COLUMN credit TEXT NOT NULL DEFAULT ''")
    db.execute(
        "CREATE TABLE IF NOT EXISTS voice (person TEXT PRIMARY KEY, voice_id TEXT, consent_file TEXT,"
        " consent_text TEXT, agreed_score REAL, created TEXT)"
    )


def get_memory(db, memory_id):
    row = db.execute("SELECT * FROM memory WHERE id = ?", (memory_id,)).fetchone()
    if not row:
        raise HTTPException(404, "No such memory.")
    return row


def speakers(row):
    return len({t["speaker"] for t in json.loads(row["turns"])})


def can_be_read_aloud(row):
    """A cloned voice reads only the person's own recorded or handwritten words, never typed or generated text."""
    return row["kind"] in ("story", "letter") and bool(row["file"]) and (bool(row["edited"]) or speakers(row) <= 1)


def as_dict(row, voices=frozenset()):
    item = dict(row)
    item["turns"] = json.loads(item["turns"])
    item["private"] = bool(item["private"])
    item["edited"] = bool(item["edited"])
    item["file"] = f"/api/memories/{item['id']}/file" if item["file"] else None
    item["can_read"] = row["teller"] in voices and can_be_read_aloud(row)
    return item


def reading_path(memory_id):
    return VAULT / f"{memory_id}.reading.wav"


def read_upload(upload: UploadFile, allowed, limit):
    """Check an upload's type and size; return (suffix, bytes)."""
    suffix = Path(upload.filename or "").suffix.lower()
    if suffix not in allowed:
        raise HTTPException(415, f"Use one of: {', '.join(sorted(allowed))}")
    body = upload.file.read(limit + 1)
    if not body or len(body) > limit:
        raise HTTPException(413, f"The file is empty or larger than {limit // (1024 * 1024)} MB.")
    return suffix, body


def save_file(suffix, body):
    VAULT.mkdir(parents=True, exist_ok=True)
    name = uuid.uuid4().hex + suffix
    (VAULT / name).write_bytes(body)
    return name
