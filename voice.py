"""Consent, cloned voices and reading saved words aloud.

A voice can only be made from a recording of that person giving permission, so the
voice that gets copied is always the voice that agreed.
"""

import logging
import subprocess
from datetime import datetime

from fastapi import APIRouter, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

import pipeline
import store

router = APIRouter()
LANGUAGES = {"hi-IN", "bn-IN", "en-IN", "gu-IN", "kn-IN", "ml-IN", "mr-IN", "od-IN", "pa-IN", "ta-IN", "te-IN"}
AGREED_FROM = 0.8


def to_wav(source, target):
    """Sarvam does not take the webm or m4a that browsers record."""
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(source), "-t", "60", "-ac", "1", "-ar", "24000", str(target)],
            check=True, capture_output=True, timeout=120,
        )
    except FileNotFoundError:
        raise HTTPException(500, "ffmpeg is not installed on this computer.")
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        raise HTTPException(415, "That recording could not be read.")


@router.get("/api/voices")
def list_voices():
    with store.database() as db:
        return [dict(r) for r in db.execute("SELECT person, consent_text, created FROM voice")]


@router.post("/api/voices", status_code=201)
def give_consent(audio: UploadFile, person: str = Form(..., max_length=80), language: str = Form("hi-IN")):
    person = person.strip()
    if not person or language not in LANGUAGES:
        raise HTTPException(422, "Give the person's name and a supported language.")
    with store.database() as db:
        if db.execute("SELECT 1 FROM voice WHERE person = ?", (person,)).fetchone():
            raise HTTPException(409, "This person already has a voice. Withdraw it first.")
    raw = store.save_file(*store.read_upload(audio, store.AUDIO_TYPES, store.MAX_AUDIO_BYTES))
    wav = store.VAULT / f"consent-{raw.split('.')[0]}.wav"
    kept = False
    try:
        to_wav(store.VAULT / raw, wav)
        transcript, _, turns = pipeline.transcribe(wav)
        if len({t["speaker"] for t in turns}) > 1:
            raise HTTPException(422, "Only the person giving permission should be heard. Record again.")
        score = pipeline.agrees_to_cloning(transcript) if transcript else 0.0
        if score < AGREED_FROM:
            raise HTTPException(422, "That did not sound like clear permission, so no voice was made.")
        voice_id = pipeline.create_voice(wav, language)
        with store.database() as db:
            db.execute(
                "INSERT INTO voice VALUES (?,?,?,?,?,?)",
                (person, voice_id, wav.name, transcript, score, datetime.now().isoformat(timespec="seconds")),
            )
        kept = True
    except HTTPException:
        raise
    except pipeline.MissingKey:
        raise HTTPException(503, pipeline.MISSING_KEY)
    except Exception:
        logging.exception("voice creation failed")
        raise HTTPException(502, "Sarvam could not make the voice. Try a clear recording of 10 to 15 seconds.")
    finally:
        (store.VAULT / raw).unlink(missing_ok=True)
        if not kept:  # without consent on record, keep nothing
            wav.unlink(missing_ok=True)
    return {"person": person, "consent_text": transcript}


@router.delete("/api/voices/{person}")
def withdraw(person: str):
    with store.database() as db:
        row = db.execute("SELECT * FROM voice WHERE person = ?", (person,)).fetchone()
        if not row:
            raise HTTPException(404, "No voice for this person.")
        try:
            pipeline.delete_voice(row["voice_id"])
        except pipeline.MissingKey:
            raise HTTPException(503, pipeline.MISSING_KEY)
        except Exception:
            logging.exception("voice deletion failed")
            raise HTTPException(502, "Sarvam could not delete the voice. It is still recorded here; try again.")
        for memory in db.execute("SELECT id FROM memory WHERE teller = ?", (person,)):
            store.reading_path(memory["id"]).unlink(missing_ok=True)
        (store.VAULT / row["consent_file"]).unlink(missing_ok=True)
        db.execute("DELETE FROM voice WHERE person = ?", (person,))
    return {"withdrawn": person}


@router.post("/api/memories/{memory_id}/reading")
def make_reading(memory_id: str):
    with store.database() as db:
        memory = store.get_memory(db, memory_id)
        voice = db.execute("SELECT voice_id FROM voice WHERE person = ?", (memory["teller"],)).fetchone()
    if not voice:
        raise HTTPException(403, f"{memory['teller']} has not given permission for a voice.")
    if not store.can_be_read_aloud(memory):
        raise HTTPException(403, "Only their own recorded or handwritten words, from one speaker, can be read aloud.")
    path = store.reading_path(memory["id"])
    if not path.exists():
        try:
            language = memory["language"] if memory["language"] in LANGUAGES else None
            pipeline.cloned_speech(voice["voice_id"], memory["text"], language, path)
        except pipeline.MissingKey:
            raise HTTPException(503, pipeline.MISSING_KEY)
        except Exception:
            path.unlink(missing_ok=True)
            logging.exception("reading failed")
            raise HTTPException(502, "Sarvam could not read this aloud. Try again.")
    return FileResponse(path, media_type="audio/wav")
