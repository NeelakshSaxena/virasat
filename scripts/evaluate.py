"""Score Sarvam speech-to-text and handwriting reading on the fetched real samples.

Costs credits. Run scripts/fetch_samples.py first. Writes data/eval/report.json.
"""

import json
import os
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

from dotenv import load_dotenv
from sarvamai import SarvamAI

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "data" / "samples"
OUT = ROOT / "data" / "eval"
DONE = ("completed", "partially_completed", "failed", "rejected")


def clean(text):
    text = unicodedata.normalize("NFC", text).lower()
    return " ".join("".join(c for c in text if unicodedata.category(c)[0] not in "PS").split())


def error_rate(truth, heard):
    """Edit distance over characters, as a share of the true length."""
    a, b = clean(truth), clean(heard)
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (x != y))
    return row[-1] / max(len(a), 1)


def speech(client, manifest):
    results = []
    for clip in manifest["speech"]:
        with (SAMPLES / clip["file"]).open("rb") as audio:
            res = client.speech_to_text.transcribe(file=audio, model="saaras:v4", language_code="hi-IN")
        results.append({"file": clip["file"], "cer": error_rate(clip["text"], res.transcript), "heard": res.transcript})
    return results


def two_speakers(client, manifest):
    """One woman then one man, joined: does batch diarization find two people?"""
    picks = [next(c for c in manifest["speech"] if c["gender"] == g)["file"] for g in ("female", "male")]
    joined = OUT / "two_people.wav"
    # Python's wave module cannot read float WAV, so join the clips with ffmpeg.
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(SAMPLES / picks[0]), "-i", str(SAMPLES / picks[1]),
         "-filter_complex", "[0]apad=pad_dur=0.8[a];[a][1]concat=n=2:v=0:a=1", "-ar", "16000", "-ac", "1", str(joined)],
        check=True,
    )
    job = client.speech_to_text_job.create_job(
        model="saaras:v4", language_code="hi-IN", with_diarization=True, num_speakers=2
    )
    job.upload_files(file_paths=[str(joined)])
    job.start()
    job.wait_until_complete(poll_interval=5, timeout=300)
    job.download_outputs(output_dir=str(OUT / "diarized"))
    out = json.loads(next((OUT / "diarized").glob("*.json")).read_text(encoding="utf-8"))
    turns = out["diarized_transcript"]["entries"]
    return {"turns": len(turns), "speakers": len({t["speaker_id"] for t in turns})}


def reading(client, items, language):
    handles = [(SAMPLES / i["file"]).open("rb") for i in items]
    try:
        job = client.doc_ai.parse(
            file=[(i["file"], h, "image/png" if i["file"].endswith(".png") else "image/jpeg")
                  for i, h in zip(items, handles)],
            model="sarvam-vision-v1", language=language, content_type="handwritten", output_format="md",
        )
    finally:
        for handle in handles:
            handle.close()
    deadline = time.time() + 600
    while client.doc_ai.get_status(job_id=job.job_id).status not in DONE:
        if time.time() > deadline:
            raise TimeoutError(job.job_id)
        time.sleep(5)
    documents = client.doc_ai.get_results(job_id=job.job_id).model_dump()["documents"]
    read = {d["filename"]: " ".join(b["text"] for p in d["pages"] for b in p["blocks"]) for d in documents}
    return [
        {"file": i["file"], "read": read.get(i["file"], ""),
         **({"cer": error_rate(i["text"], read.get(i["file"], ""))} if "text" in i else {})}
        for i in items
    ]


def main(names):
    load_dotenv(ROOT / ".env", override=True)
    client = SarvamAI(api_subscription_key=os.environ["SARVAM_API_KEY"], timeout=120)
    manifest = json.loads((SAMPLES / "manifest.json").read_text(encoding="utf-8"))
    OUT.mkdir(parents=True, exist_ok=True)
    report_path = OUT / "report.json"
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else {}
    checks = {
        "speech": lambda: speech(client, manifest),
        "two_speakers": lambda: two_speakers(client, manifest),
        "english_handwriting": lambda: reading(client, manifest["english_lines"][:4], "en-IN"),
        "hindi_handwriting": lambda: reading(client, manifest["hindi_words"][:4], "hi-IN"),
    }
    for name in names or checks:
        report[name] = checks[name]()
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(name, json.dumps(report[name], ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
