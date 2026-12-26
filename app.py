"""Virasat: a family memory vault.

    venv\\Scripts\\python.exe -m uvicorn app:app
"""

import json
import logging
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

import pipeline

ROOT = Path(__file__).resolve().parent
VAULT = ROOT / "data" / "vault"
MAX_AUDIO_BYTES = 25 * 1024 * 1024
MAX_TEXT = 10_000
AUDIO_TYPES = {".wav", ".mp3", ".m4a", ".ogg", ".webm", ".flac", ".aac", ".opus"}
PRIVATE_FROM = 0.5

app = FastAPI(title="Virasat")
# Local app: refuse other hostnames, so a web page can't reach it through DNS tricks.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])


@app.middleware("http")
async def same_origin_writes(request: Request, call_next):
    """Another website must not be able to add memories or spend credits."""
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD") and origin and urlsplit(origin).netloc != request.headers.get("host"):
        return JSONResponse({"detail": "cross-site request refused"}, status_code=403)
    return await call_next(request)


def database():
    VAULT.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(VAULT / "virasat.db")
    db.row_factory = sqlite3.Row
    db.execute(
        "CREATE TABLE IF NOT EXISTS memory (id TEXT PRIMARY KEY, created TEXT, teller TEXT, language TEXT,"
        " text TEXT, english TEXT, turns TEXT, audio TEXT, private INTEGER, private_score REAL)"
    )
    return db


def as_dict(row):
    item = dict(row)
    item["turns"] = json.loads(item["turns"])
    item["private"] = bool(item["private"])
    item["audio"] = f"/api/memories/{item['id']}/audio" if item["audio"] else None
    return item


@app.get("/")
def home():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/memories")
def list_memories():
    with closing(database()) as db:
        return [as_dict(r) for r in db.execute("SELECT * FROM memory ORDER BY created DESC")]


@app.post("/api/memories", status_code=201)
def add_memory(teller: str = Form(..., max_length=80), text: str = Form(""), audio: UploadFile | None = None):
    teller, text = teller.strip(), text.strip()
    if not teller or bool(text) == bool(audio):
        raise HTTPException(422, "Give the teller's name and either a recording or written text.")
    if len(text) > MAX_TEXT:
        raise HTTPException(413, "That text is too long.")
    memory_id, saved, turns = uuid.uuid4().hex, None, []
    VAULT.mkdir(parents=True, exist_ok=True)
    if audio:
        suffix = Path(audio.filename or "").suffix.lower()
        if suffix not in AUDIO_TYPES:
            raise HTTPException(415, f"Use one of: {', '.join(sorted(AUDIO_TYPES))}")
        body = audio.file.read(MAX_AUDIO_BYTES + 1)
        if not body or len(body) > MAX_AUDIO_BYTES:
            raise HTTPException(413, "The recording is empty or larger than 25 MB.")
        saved = memory_id + suffix
        (VAULT / saved).write_bytes(body)  # kept even if Sarvam fails: a recording can't be redone
    try:
        if saved:
            text, language, turns = pipeline.transcribe(VAULT / saved)
            if not text:
                raise HTTPException(422, "No speech was heard in that recording.")
        else:
            language = pipeline.identify_language(text)
        english = pipeline.to_english(text, language)
        score = pipeline.private_probability(text)
    except HTTPException:
        raise
    except Exception:
        logging.exception("processing failed")
        kept = f" The recording is kept as data/vault/{saved}." if saved else ""
        raise HTTPException(502, "Sarvam could not process this. Try again." + kept)
    with closing(database()) as db, db:
        db.execute(
            "INSERT INTO memory VALUES (?,?,?,?,?,?,?,?,?,?)",
            (memory_id, datetime.now().isoformat(timespec="seconds"), teller, language, text, english,
             json.dumps(turns, ensure_ascii=False), saved, score >= PRIVATE_FROM, score),
        )
        return as_dict(db.execute("SELECT * FROM memory WHERE id = ?", (memory_id,)).fetchone())


class Privacy(BaseModel):
    private: bool


@app.patch("/api/memories/{memory_id}")
def set_privacy(memory_id: str, change: Privacy):
    with closing(database()) as db, db:
        if not db.execute("UPDATE memory SET private = ? WHERE id = ?", (change.private, memory_id)).rowcount:
            raise HTTPException(404, "No such memory.")
    return {"private": change.private}


@app.get("/api/memories/{memory_id}/audio")
def get_audio(memory_id: str):
    with closing(database()) as db:
        row = db.execute("SELECT audio FROM memory WHERE id = ?", (memory_id,)).fetchone()
    if not row or not row["audio"]:
        raise HTTPException(404, "No recording.")
    return FileResponse(VAULT / row["audio"])
