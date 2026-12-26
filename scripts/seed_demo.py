"""Fill the vault with the invented family: speak each story with Bulbul, then save it like a real recording.

Run while the app is running. Costs credits.
"""

import base64
import json
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import pipeline  # noqa: E402

APP = "http://127.0.0.1:8000"


def main():
    family = json.loads((ROOT / "sample" / "family.json").read_text(encoding="utf-8"))
    for story in family["stories"]:
        speech = pipeline.client().text_to_speech.convert(
            text=story["text"], language_code=story["language"], speaker=story["speaker"],
            model="bulbul:v4-flash", speech_sample_rate=16000, output_audio_codec="wav",
        )
        res = httpx.post(
            f"{APP}/api/memories",
            data={"teller": story["teller"]},
            files={"audio": ("story.wav", base64.b64decode(speech.audios[0]), "audio/wav")},
            timeout=700,
        )
        res.raise_for_status()
        saved = res.json()
        print(saved["teller"], saved["language"], f"private={saved['private']} ({saved['private_score']:.2f})", flush=True)


if __name__ == "__main__":
    main()
