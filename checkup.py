"""One small live call per Sarvam product; writes CHECKUP.md.

    venv\\Scripts\\python.exe checkup.py              # every check
    venv\\Scripts\\python.exe checkup.py tts dictate  # only these (saves credits)

Inputs are synthetic (TTS voices, a rendered letter): no real person is cloned.
Put a real handwritten scan at data/samples/letter.jpg to test that instead.
"""

import base64
import io
import json
import os
import sys
import time
import wave
from datetime import datetime
from pathlib import Path

import httpx
from dotenv import load_dotenv
from PIL import Image, ImageDraw, ImageFont
from sarvamai import SarvamAI
from sarvamai.core.api_error import ApiError

ROOT = Path(__file__).parent
WORK = ROOT / "data" / "checkup"
RESULTS = WORK / "results.json"

LINE_A = "जब मैं छोटी थी, हमारे आँगन में आम का एक पेड़ था।"
LINE_B = "दादी, उस पेड़ के आम कैसे थे?"
LETTER = ["My dear Meena,", "The mangoes are ripe this year.", "Come home before the rains.", "With love, Dadi"]
VISION_MODELS = ["gemma4", "glm5.3-flash", "qwen38-27b", "deepseekv4.1-flash-1214"]

load_dotenv(ROOT / ".env", override=True)
KEY = os.environ.get("SARVAM_API_KEY", "").strip()


def need(path):
    if not path.exists():
        raise RuntimeError(f"missing {path.name}: run the check that creates it first")
    return path


def speak(client, text, speaker, path):
    res = client.text_to_speech.convert(
        text=text, language_code="hi-IN", speaker=speaker,
        model="bulbul:v4-flash", speech_sample_rate=16000, output_audio_codec="wav",
    )
    path.write_bytes(base64.b64decode(res.audios[0]))


def join_wavs(paths, out):
    with wave.open(str(out), "wb") as target:
        for i, path in enumerate(paths):
            with wave.open(str(path), "rb") as source:
                if i == 0:
                    target.setparams(source.getparams())
                else:  # half a second of silence between speakers
                    target.writeframes(b"\0" * (source.getframerate() // 2 * source.getsampwidth()))
                target.writeframes(source.readframes(source.getnframes()))


def seconds(path):
    with wave.open(str(path), "rb") as audio:
        return audio.getnframes() / audio.getframerate()


def check_tts(client):
    a, b = WORK / "speaker_a.wav", WORK / "speaker_b.wav"
    speak(client, LINE_A, "shubh_hi_devotional", a)
    speak(client, LINE_B, "simran_en_customer", b)
    join_wavs([a, b], WORK / "conversation.wav")
    # Voice cloning needs a 5s minimum reference.
    speak(client, " ".join([LINE_A] * 3), "shubh_hi_devotional", WORK / "reference.wav")
    return f"bulbul:v4-flash made {seconds(a):.1f}s and {seconds(b):.1f}s of Hindi"


def check_stt(client):
    job = client.speech_to_text_job.create_job(
        model="saaras:v4", mode="transcribe", language_code="hi-IN",
        with_diarization=True, num_speakers=2,
    )
    job.upload_files(file_paths=[str(need(WORK / "conversation.wav"))])
    job.start()
    job.wait_until_complete(poll_interval=5, timeout=300)
    if not job.is_successful():
        raise RuntimeError(f"job failed: {job.get_file_results()}")
    job.download_outputs(output_dir=str(WORK / "stt"))
    out = json.loads(next((WORK / "stt").glob("*.json")).read_text(encoding="utf-8"))
    turns = (out.get("diarized_transcript") or {}).get("entries", [])
    speakers = sorted({t["speaker_id"] for t in turns})
    return f"{len(turns)} turns, speakers {speakers}: {out.get('transcript')}"


def check_dictate(client):
    with need(WORK / "speaker_a.wav").open("rb") as audio:
        res = client.dictate.transcribe(file=audio, language_code="hi-IN")
    return f"{res.model}: {res.text} (degraded={res.degraded})"


def make_letter():
    real = ROOT / "data" / "samples" / "letter.jpg"
    if real.exists():
        return real, "your scan"
    image = Image.new("RGB", (900, 420), "#f5efdc")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(r"C:\Windows\Fonts\Inkfree.ttf", 46)
    for i, line in enumerate(LETTER):
        draw.text((50, 40 + i * 85), line, font=font, fill="#1d2a6b")
    path = WORK / "letter.jpg"
    image.save(path, quality=90)
    return path, "handwriting-style font, NOT real handwriting"


def check_document_ai(client):
    path, source = make_letter()
    with path.open("rb") as scan:
        job = client.doc_ai.parse(
            file=[(path.name, scan, "image/jpeg")], model="sarvam-vision-v1",
            language="en-IN", content_type="handwritten", output_format="md",
        )
    deadline = time.time() + 300
    while (status := client.doc_ai.get_status(job_id=job.job_id).status) not in (
        "completed", "partially_completed", "failed", "rejected"
    ):
        if time.time() > deadline:
            raise RuntimeError(f"still {status} after 5 minutes (job {job.job_id})")
        time.sleep(5)
    if status != "completed":
        raise RuntimeError(f"job {status} (job {job.job_id})")
    result = client.doc_ai.get_results(job_id=job.job_id)
    (WORK / "doc_ai.json").write_text(result.model_dump_json(indent=2), encoding="utf-8")
    return f"sarvam-vision-v1 on {source}; output saved to data/checkup/doc_ai.json"


def translate(client, model):
    res = client.text.translate(
        input=LINE_A, source_language_code="hi-IN", target_language_code="en-IN", model=model,
    )
    return res.translated_text


def check_voice_clone(client):
    with need(WORK / "reference.wav").open("rb") as clip:
        voice_id = client.voice_cloning.create_voice(
            file=clip, name="virasat-checkup", language="hi-IN"
        ).data.voice_id
    try:
        res = client.voice_cloning.convert(voice_id=voice_id, text=LINE_B, language_code="hi-IN")
        audio = base64.b64decode(res.audio_b64)
        (WORK / "cloned.wav").write_bytes(audio)
    finally:
        deleted = httpx.delete(
            f"https://api.sarvam.ai/voices/delete/{voice_id}",
            headers={"api-subscription-key": KEY}, timeout=60,
        ).status_code
    return f"/voices/create and /voices/clone made {len(audio)} bytes; test voice delete returned {deleted}"


def chat(client, model, content, **extra):
    res = client.chat.completions_v2(
        model=model, messages=[{"role": "user", "content": content}], max_tokens=1500, **extra
    )
    reply = (res.choices[0].message.content or "").strip()
    if not reply:
        raise RuntimeError(f"empty reply (finish_reason={res.choices[0].finish_reason})")
    return reply[:200]


def check_prism(client):
    res = client.decisions.create(
        model="sarvam-prism",
        state="Please do not tell anyone, but I sold my gold bangles to pay for your father's school.",
        questions={"private": {"type": "noul", "instructions": "Did the speaker ask to keep this private?"}},
    )
    return f"P(private) = {res.answers['private'].noul:.3f}"


def check_vision(client, model):
    buffer = io.BytesIO()
    image = Image.new("RGB", (256, 256), "white")
    ImageDraw.Draw(image).ellipse((48, 48, 208, 208), fill="red")
    image.save(buffer, "PNG")
    url = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()
    extra = {} if model == "gemma4" else {"reasoning_effort": "low"}
    return chat(client, model, [
        {"type": "text", "text": "What shape and colour is this? Answer in five words."},
        {"type": "image_url", "image_url": {"url": url}},
    ], **extra)


def check_transliterate(client):
    return client.text.transliterate(
        input=LINE_B, source_language_code="hi-IN", target_language_code="en-IN"
    ).transliterated_text


def check_language_id(client):
    res = client.text.identify_language(input=LINE_B)
    return f"{res.language_code}, {res.script_code}"


CHECKS = {
    "tts": check_tts,
    "stt": check_stt,
    "dictate": check_dictate,
    "document_ai": check_document_ai,
    "mayura": lambda c: translate(c, "mayura:v1"),
    "sarvam_translate": lambda c: translate(c, "sarvam-translate:v1"),
    "transliterate": check_transliterate,
    "language_id": check_language_id,
    "voice_clone": check_voice_clone,
    "sarvam_105b": lambda c: chat(c, "sarvam-105b", "Reply in Hindi with one short greeting.", reasoning_effort="low"),
    "prism": check_prism,
    **{f"vision_{m}": (lambda c, m=m: check_vision(c, m)) for m in VISION_MODELS},
}

NOT_CALLED = """## Not called by this script

- **Voice Agents web SDK** (`@sarvam/voice-agents-sdk`, npm 0.0.42): needs `org_id`, `workspace_id` and an `app_id` for an agent committed in the dashboard. Its documented quickstart also puts the API key in browser code, so do not ship it that way.
- **Content Studio**: the docs do list APIs for dubbing and voice cloning (cloning is checked above). Dubbing is not called: it costs ₹40 per minute and nothing in the app needs it yet.
- **Cowork**: no API found in the docs index.
"""


def write_report(results):
    lines = [
        "# Sarvam checkup", "",
        "Generated by `checkup.py`. Inputs are synthetic, so this shows each API works, not how accurate it is on real family recordings.",
        "", "| Check | Result | Detail | When |", "|---|---|---|---|",
    ]
    for name in CHECKS:
        r = results.get(name)
        if r:
            detail = r["detail"].replace("\n", " ").replace("|", "\\|")
            lines.append(f"| {name} | {'worked' if r['ok'] else 'FAILED'} | {detail} | {r['at']} |")
        else:
            lines.append(f"| {name} | not run | | |")
    (ROOT / "CHECKUP.md").write_text("\n".join(lines) + "\n\n" + NOT_CALLED, encoding="utf-8")


def main(names):
    unknown = [n for n in names if n not in CHECKS]
    if unknown:
        sys.exit(f"Unknown check(s) {unknown}. Choose from: {', '.join(CHECKS)}")
    if not KEY:
        sys.exit("SARVAM_API_KEY is empty. Put your key in .env, save the file, and run again.")
    WORK.mkdir(parents=True, exist_ok=True)
    client = SarvamAI(api_subscription_key=KEY, timeout=120)
    results = json.loads(RESULTS.read_text(encoding="utf-8")) if RESULTS.exists() else {}
    for name in names or CHECKS:
        try:
            ok, detail = True, CHECKS[name](client)
        except ApiError as e:  # str(e) would dump response headers
            ok, detail = False, f"HTTP {e.status_code}: {e.body}"
        except Exception as e:
            ok, detail = False, f"{type(e).__name__}: {e}"
        results[name] = {"ok": ok, "detail": str(detail)[:500], "at": f"{datetime.now():%Y-%m-%d %H:%M}"}
        RESULTS.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        write_report(results)
        print(("OK   " if ok else "FAIL ") + name, flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
