"""Fill the vault with the invented family, through the running app like a real user. Costs credits.

    python scripts\\seed_demo.py                       # everything
    python scripts\\seed_demo.py letter photo voice    # only these

Every voice here is synthetic (Bulbul), including the "permission" recording.
The letter is drawn with the Windows font Ink Free; the photo is a simple drawing.
"""

import base64
import io
import json
import sys
from pathlib import Path

import httpx
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import pipeline  # noqa: E402

APP = "http://127.0.0.1:8000"
FAMILY = json.loads((ROOT / "sample" / "family.json").read_text(encoding="utf-8"))
CONSENT = (
    "मैं कमला, अपनी मर्ज़ी से इजाज़त देती हूँ कि यह ऐप मेरी आवाज़ की नकल बनाए और उसी आवाज़ में "
    "मेरी कहानियाँ और चिट्ठियाँ पढ़कर सुनाए। मैं जब चाहूँ यह इजाज़त वापस ले सकती हूँ।"
)


def speech(text, language, speaker):
    res = pipeline.client().text_to_speech.convert(
        text=text, language_code=language, speaker=speaker,
        model="bulbul:v4-flash", speech_sample_rate=16000, output_audio_codec="wav",
    )
    return base64.b64decode(res.audios[0])


def post(path, **kwargs):
    res = httpx.post(APP + path, timeout=700, **kwargs)
    if res.is_error:
        sys.exit(f"{path} failed: {res.status_code} {res.text}")
    return res.json()


def save(teller, kind, name, body, **data):
    saved = post("/api/memories", data={"teller": teller, "kind": kind, **data}, files={"file": (name, body)})
    print(kind, saved["teller"], saved["language"], f"private={saved['private']}", flush=True)


def picture(image):
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def stories():
    for s in FAMILY["stories"]:
        save(s["teller"], "story", "story.wav", speech(s["text"], s["language"], s["speaker"]))


def letter():
    item = next(x for x in FAMILY["letters"] if x["language"] == "en-IN")
    page = Image.new("RGB", (1000, 480), "#f5efdc")
    draw = ImageDraw.Draw(page)
    font = ImageFont.truetype(r"C:\Windows\Fonts\Inkfree.ttf", 40)
    for i, line in enumerate(item["text"].split("\n")):
        draw.text((50, 40 + i * 80), line, font=font, fill="#1d2a6b")
    save(item["from"], "letter", "letter.png", picture(page), language=item["language"])


def photo():
    scene = Image.new("RGB", (640, 420), "#bfe3f5")
    draw = ImageDraw.Draw(scene)
    draw.rectangle((0, 320, 640, 420), fill="#7a9a4a")
    draw.rectangle((295, 190, 345, 340), fill="#6b4a2b")
    draw.ellipse((170, 40, 470, 240), fill="#2f6b32")
    for x, y in ((230, 120), (300, 170), (380, 100), (410, 180), (260, 190)):
        draw.ellipse((x, y, x + 24, y + 32), fill="#f2b21f")
    save("Kamla (Dadi)", "photo", "tree.png", picture(scene), text="हमारे आँगन वाला आम का पेड़")


def voice():
    post("/api/voices", data={"person": "Kamla (Dadi)", "language": "hi-IN"},
         files={"audio": ("consent.wav", speech(CONSENT, "hi-IN", "simran_en_customer"))})
    print("voice made for Kamla (Dadi), from a synthetic permission recording", flush=True)


STEPS = {"stories": stories, "letter": letter, "photo": photo, "voice": voice}

if __name__ == "__main__":
    for name in sys.argv[1:] or STEPS:
        STEPS[name]()
