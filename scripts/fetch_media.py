"""Fetch the demo's real photos and recordings into static/media/ and write their credits.

Photos: Spawning/PD12M (public domain or CC0). Recordings: google/fleurs (CC-BY 4.0).
They illustrate the demo. Nobody heard in them is part of the invented family, and nobody is voice-cloned.
"""

import io
import json
import subprocess
import sys
import urllib.request
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "static" / "media"
sys.path.insert(0, str(ROOT))
import pipeline  # noqa: E402
PD = "https://pd12m.s3.us-west-2.amazonaws.com/images/"
PHOTOS = {
    "mango-tree": (PD + "d672d532-9819-5a2e-81d4-2e2795b4ead5.jpeg", "CC0"),
    "mangoes": (PD + "0346cf5d-2129-5047-8e21-f3f22894bb7a.jpeg", "CC0"),
    "bangle": (PD + "486e9f0a-4e1f-5ff7-9a4a-71c037c52a90.jpeg", "CC0"),
    "station": (PD + "d7a7f044-6825-54cf-8585-b0c2349b74d2.jpeg", "Public domain"),
    "durga": (PD + "90121512-23e2-5b2f-9de8-69e95e752fc5.jpeg", "CC0"),
    "letter": (PD + "77d0fab0-cd93-596f-8c82-1e60d651f87c.jpeg", "CC0"),
}


def get(url):
    with urllib.request.urlopen(url, timeout=120) as res:
        return res.read()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    credits = {}
    for name, (url, licence) in PHOTOS.items():
        image = Image.open(io.BytesIO(get(url))).convert("RGB")
        image.thumbnail((1200, 1200))
        image.save(OUT / f"{name}.jpg", quality=80, optimize=True)
        credits[f"{name}.jpg"] = {"source": "Spawning/PD12M", "licence": licence, "url": url}

    samples = ROOT / "data" / "samples"
    manifest = json.loads((samples / "manifest.json").read_text(encoding="utf-8"))
    for name, source in (("voice-woman", "fleurs_female_3.wav"), ("voice-man", "fleurs_male_2.wav")):
        clip = next(c for c in manifest["speech"] if c["file"] == source)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(samples / source),
                        "-ac", "1", "-b:a", "64k", str(OUT / f"{name}.mp3")], check=True)
        credits[f"{name}.mp3"] = {"source": "google/fleurs (converted to MP3)", "licence": "CC-BY 4.0",
                                  "url": "https://huggingface.co/datasets/google/fleurs", "text": clip["text"]}
        # What Sarvam makes of the real voice, shown on the home page. Costs a little.
        heard = pipeline.client().speech_to_text.transcribe(
            file=(OUT / f"{name}.mp3").open("rb"), model="saaras:v4", language_code="hi-IN").transcript
        credits[f"{name}.mp3"] |= {"heard": heard, "english": pipeline.to_english(heard, "hi-IN")}
    (OUT / "credits.json").write_text(json.dumps(credits, ensure_ascii=False, indent=2), encoding="utf-8")
    print(len(credits), "files")


if __name__ == "__main__":
    main()
