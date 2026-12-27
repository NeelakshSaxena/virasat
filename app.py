"""Virasat: a family memory vault.

    venv\\Scripts\\python.exe -m uvicorn app:app
"""

import html
import io
import json
import logging
import re
import uuid
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

import pipeline
import store
import voice

MAX_TEXT = 10_000
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_QUESTION_AUDIO = 10 * 1024 * 1024
MAX_SOURCES_CHARS = 60_000
IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".webp"}
PRIVATE_FROM = 0.5

app = FastAPI(title="Virasat")
# Local app: refuse other hostnames, so a web page can't reach it through DNS tricks.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])
app.include_router(voice.router)
app.mount("/media", StaticFiles(directory=Path(__file__).resolve().parent / "static" / "media"), name="media")


@app.middleware("http")
async def same_origin_writes(request: Request, call_next):
    """Another website must not be able to add memories or spend credits."""
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD") and origin and urlsplit(origin).netloc != request.headers.get("host"):
        return JSONResponse({"detail": "cross-site request refused"}, status_code=403)
    return await call_next(request)


@app.get("/")
def home():
    return FileResponse(Path(__file__).resolve().parent / "static" / "index.html")


@app.get("/api/memories")
def list_memories():
    with store.database() as db:
        voices = {r["person"] for r in db.execute("SELECT person FROM voice")}
        return [store.as_dict(r, voices) for r in db.execute("SELECT * FROM memory ORDER BY created DESC")]


def as_jpeg(body):
    """Re-encode a picture: proves it is one, and drops location data hidden in the file."""
    try:
        image = ImageOps.exif_transpose(Image.open(io.BytesIO(body))).convert("RGB")
    except Exception:
        raise HTTPException(415, "That file is not a picture.")
    image.thumbnail((2000, 2000))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=90)
    return out.getvalue()


@app.post("/api/memories", status_code=201)
def add_memory(
    teller: str = Form(..., max_length=80),
    kind: str = Form("story"),
    text: str = Form(""),
    language: str = Form("hi-IN"),
    credit: str = Form("", max_length=200),
    file: UploadFile | None = None,
):
    """story: a recording or written words. letter: a scan. photo: a picture, with an optional note."""
    teller, text = teller.strip(), text.strip()
    if not teller or kind not in ("story", "letter", "photo"):
        raise HTTPException(422, "Say whose memory this is.")
    if len(text) > MAX_TEXT:
        raise HTTPException(413, "That text is too long.")
    if kind == "story" and bool(text) == bool(file):
        raise HTTPException(422, "Give either a recording or written text.")
    if kind != "story" and not file:
        raise HTTPException(422, "Choose a picture.")
    if kind == "letter" and language not in voice.LANGUAGES:
        raise HTTPException(422, "Choose the letter's language.")

    saved = None
    if file:
        if kind == "story":
            saved = store.save_file(*store.read_upload(file, store.AUDIO_TYPES, store.MAX_AUDIO_BYTES))
        else:
            _, body = store.read_upload(file, IMAGE_TYPES, MAX_IMAGE_BYTES)
            saved = store.save_file(".jpg", as_jpeg(body))
    # The original stays on disk even if Sarvam fails: a recording can't be redone.
    turns, english = [], None
    try:
        if kind == "story" and saved:
            text, language, turns = pipeline.transcribe(store.VAULT / saved)
        elif kind == "letter":
            text = pipeline.read_scan(store.VAULT / saved, language)
        elif kind == "photo":
            english = pipeline.caption((store.VAULT / saved).read_bytes())
            language = pipeline.identify_language(text) if text else "en-IN"
        else:
            language = pipeline.identify_language(text)
        if kind != "photo" and not text:
            raise HTTPException(422, "No words were found in that file.")
        if english is None:
            english = pipeline.to_english(text, language)
        score = pipeline.private_probability("\n".join(filter(None, [text, english])))
    except HTTPException:
        raise
    except pipeline.MissingKey:
        kept = f" Your file is kept as data/vault/{saved}." if saved else ""
        raise HTTPException(503, pipeline.MISSING_KEY + kept)
    except Exception:
        logging.exception("processing failed")
        kept = f" The file is kept as data/vault/{saved}." if saved else ""
        raise HTTPException(502, "Sarvam could not process this. Try again." + kept)

    memory_id = uuid.uuid4().hex
    with store.database() as db:
        db.execute(
            "INSERT INTO memory (id, created, teller, language, text, english, turns, file, private,"
            " private_score, kind, credit) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (memory_id, datetime.now().isoformat(timespec="seconds"), teller, language, text, english,
             json.dumps(turns, ensure_ascii=False), saved, score >= PRIVATE_FROM, score, kind, credit.strip()),
        )
        return store.as_dict(store.get_memory(db, memory_id))


class Change(BaseModel):
    private: bool | None = None
    text: str | None = Field(None, max_length=MAX_TEXT)


@app.patch("/api/memories/{memory_id}")
def change_memory(memory_id: str, change: Change):
    """Set privacy, or correct words that were heard or read wrongly."""
    with store.database() as db:
        memory = store.get_memory(db, memory_id)
    text = (change.text or "").strip()
    if change.text is not None and text != memory["text"]:
        if not text:
            raise HTTPException(422, "The words cannot be empty.")
        english = memory["english"]  # a photo keeps its caption; only the note changes
        if memory["kind"] != "photo":
            try:
                english = pipeline.to_english(text, memory["language"])
            except pipeline.MissingKey:
                raise HTTPException(503, pipeline.MISSING_KEY)
            except Exception:
                logging.exception("translation failed")
                raise HTTPException(502, "Sarvam could not translate the correction. Try again.")
        with store.database() as db:
            db.execute("UPDATE memory SET text = ?, english = ?, turns = '[]', edited = 1 WHERE id = ?",
                       (text, english, memory_id))
        store.reading_path(memory["id"]).unlink(missing_ok=True)
    with store.database() as db:
        if change.private is not None:
            db.execute("UPDATE memory SET private = ? WHERE id = ?", (change.private, memory_id))
        return store.as_dict(store.get_memory(db, memory_id))


@app.get("/api/memories/{memory_id}/file")
def get_file(memory_id: str):
    with store.database() as db:
        memory = store.get_memory(db, memory_id)
    if not memory["file"]:
        raise HTTPException(404, "No file.")
    return FileResponse(store.VAULT / memory["file"])


def shareable(db):
    """What may leave the vault through answers and the book. Private memories never do."""
    return db.execute("SELECT * FROM memory WHERE private = 0 ORDER BY teller, created").fetchall()


@app.post("/api/ask")
def ask(question: str = Form("", max_length=500), audio: UploadFile | None = None):
    question = question.strip()
    recording = store.read_upload(audio, store.AUDIO_TYPES, MAX_QUESTION_AUDIO) if audio else None
    if bool(question) == bool(recording):
        raise HTTPException(422, "Type a question or record one.")
    with store.database() as db:
        memories, used = [], 0
        for row in shareable(db):
            words = "\n".join(filter(None, [row["text"], row["english"] if row["kind"] == "photo" else None]))
            used += len(words)
            if used > MAX_SOURCES_CHARS:
                break
            memories.append({"id": row["id"], "teller": row["teller"], "text": words})
    try:
        if recording:
            question = pipeline.dictate(recording[1], "question" + recording[0])
            if not question:
                raise HTTPException(422, "No question was heard.")
        reply = pipeline.answer(question, memories) if memories else "NONE"
        cited = sorted({int(n) for n in re.findall(r"\[(\d+)\]", reply) if 0 < int(n) <= len(memories)})
        if not cited:  # an answer that cites nothing is not from the family
            return {"question": question, "answer": None, "sources": [], "audio": None}
        spoken = re.sub(r"\s*\[\d+(?:,\s*\d+)*\]", "", reply).strip()
        language = pipeline.identify_language(spoken)
        sound = pipeline.narrate(spoken, language) if language in voice.LANGUAGES else None
    except HTTPException:
        raise
    except pipeline.MissingKey:
        raise HTTPException(503, pipeline.MISSING_KEY)
    except Exception:
        logging.exception("ask failed")
        raise HTTPException(502, "Sarvam could not answer just now. Try again.")
    return {
        "question": question,
        "answer": reply,
        "sources": [{"number": n, **memories[n - 1]} for n in cited],
        "audio": sound,
    }


@app.get("/book", response_class=HTMLResponse)
def book():
    """A printable family book: open it and use the browser's Print, then Save as PDF."""
    with store.database() as db:
        rows = shareable(db)
    esc = html.escape
    chapters, last = [], None
    for row in rows:
        if row["teller"] != last:
            last = row["teller"]
            chapters.append(f"<h2>{esc(last)}</h2>")
        parts = []
        if row["kind"] != "story" and row["file"]:
            parts.append(f'<img src="/api/memories/{row["id"]}/file" alt="{row["kind"]}">')
        if row["text"]:
            parts.append(f'<p class="original">{esc(row["text"])}</p>')
        if row["english"] and row["english"] != row["text"]:
            label = "Caption (machine-written)" if row["kind"] == "photo" else "Machine translation"
            parts.append(f'<p class="english"><small>{label}</small><br>{esc(row["english"])}</p>')
        if row["credit"]:
            parts.append(f'<p class="english"><small>{esc(row["credit"])}</small></p>')
        chapters.append(f"<article>{''.join(parts)}</article>")
    body = "".join(chapters) or "<p>No shareable memories yet.</p>"
    return (
        "<!doctype html><html lang='en'><meta charset='utf-8'><title>Our family book</title><style>"
        "body{font:16px/1.7 Georgia,'Noto Serif',serif;max-width:38rem;margin:2rem auto;padding:0 1rem;color:#241f1a}"
        "h1,h2{color:#9a3b1f}article{margin:1.5rem 0;break-inside:avoid}img{max-width:100%}"
        ".original{white-space:pre-line}.english{color:#6b6056;white-space:pre-line}</style>"
        f"<h1>Virasat: our family book</h1>{body}</html>"
    )
