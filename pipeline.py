"""The Sarvam calls that turn a story into a saved memory."""

import json
import os
import re
import tempfile
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from sarvamai import SarvamAI

ROOT = Path(__file__).resolve().parent
# Mayura kept the facts better than sarvam-translate on our family stories (docs/DATA.md),
# so it goes first; sarvam-translate covers the languages Mayura does not.
MAYURA_LANGUAGES = {"bn-IN", "gu-IN", "hi-IN", "kn-IN", "ml-IN", "mr-IN", "od-IN", "pa-IN", "ta-IN", "te-IN"}
TRANSLATE_LIMIT = 900  # Mayura accepts 1000 characters per call, sarvam-translate 2000
PRIVATE_QUESTION = (
    "Is this a private family matter the teller would not want shared widely, such as a secret, "
    "money trouble, illness, a family quarrel, or a request not to tell anyone?"
)


@lru_cache
def client():
    load_dotenv(ROOT / ".env", override=True)
    return SarvamAI(api_subscription_key=os.environ["SARVAM_API_KEY"], timeout=120)


def transcribe(path):
    """Batch speech-to-text with speaker labels. Returns (text, language, turns)."""
    job = client().speech_to_text_job.create_job(model="saaras:v4", language_code="unknown", with_diarization=True)
    job.upload_files(file_paths=[str(path)])
    job.start()
    job.wait_until_complete(poll_interval=3, timeout=600)
    if not job.is_successful():
        raise RuntimeError("transcription failed")
    with tempfile.TemporaryDirectory() as folder:
        job.download_outputs(output_dir=folder)
        out = json.loads(next(Path(folder).glob("*.json")).read_text(encoding="utf-8"))
    turns = [
        {"speaker": t["speaker_id"], "text": t["transcript"]}
        for t in (out.get("diarized_transcript") or {}).get("entries", [])
    ]
    return out["transcript"].strip(), out.get("language_code"), turns


def identify_language(text):
    return client().text.identify_language(input=text[:900]).language_code


def chunks(text, limit=TRANSLATE_LIMIT):
    """Split at sentence ends so each piece fits one translation call."""
    pieces, current = [], ""
    for sentence in re.split(r"(?<=[।.?!\n])\s*", text):
        while len(sentence) > limit:  # one very long sentence: cut it
            pieces.extend([current] if current else [])
            pieces.append(sentence[:limit])
            current, sentence = "", sentence[limit:]
        if current and len(current) + len(sentence) + 1 > limit:
            pieces.append(current)
            current = ""
        current = f"{current} {sentence}".strip()
    return pieces + ([current] if current else [])


def to_english(text, language):
    if not language or language == "en-IN":
        return text if language == "en-IN" else ""
    model = "mayura:v1" if language in MAYURA_LANGUAGES else "sarvam-translate:v1"
    return " ".join(
        client().text.translate(
            input=piece, source_language_code=language, target_language_code="en-IN", model=model
        ).translated_text
        for piece in chunks(text)
    )


def private_probability(text):
    res = client().decisions.create(
        model="sarvam-prism", state=text, questions={"private": {"type": "noul", "instructions": PRIVATE_QUESTION}}
    )
    return res.answers["private"].noul
