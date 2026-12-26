"""Download a few real samples from Hugging Face into data/samples/ (git-ignored).

Used only to test accuracy. Nobody in these datasets is ever voice-cloned.
"""

import json
import urllib.parse
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "data" / "samples"


def rows(dataset, config, split, length):
    query = urllib.parse.urlencode(
        {"dataset": dataset, "config": config, "split": split, "offset": 0, "length": length}
    )
    with urllib.request.urlopen(f"https://datasets-server.huggingface.co/rows?{query}", timeout=60) as res:
        data = json.load(res)
    names = {f["name"]: f["type"].get("names") for f in data["features"]}
    return [r["row"] for r in data["rows"]], names


def save(url, path):
    with urllib.request.urlopen(url, timeout=60) as res:
        path.write_bytes(res.read())


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = {"speech": [], "english_lines": [], "hindi_words": []}

    speech, names = rows("google/fleurs", "hi_in", "validation", 60)
    counts = {}
    for row in speech:
        gender = names["gender"][row["gender"]]
        if counts.get(gender, 0) >= 3:
            continue
        counts[gender] = counts.get(gender, 0) + 1
        file = f"fleurs_{gender}_{counts[gender]}.wav"
        save(row["audio"][0]["src"], OUT / file)
        manifest["speech"].append({"file": file, "gender": gender, "text": row["raw_transcription"]})

    lines, _ = rows("Teklia/IAM-line", "default", "test", 6)
    for i, row in enumerate(lines):
        file = f"iam_{i}.jpg"
        save(row["image"]["src"], OUT / file)
        manifest["english_lines"].append({"file": file, "text": row["text"]})

    words, _ = rows("Yashaswin13/Hindi_handwritten_dataset", "default", "train", 8)
    for i, row in enumerate(words):
        file = f"hindi_word_{i}.png"
        save(row["image"]["src"], OUT / file)
        manifest["hindi_words"].append({"file": file})

    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print({k: len(v) for k, v in manifest.items()})


if __name__ == "__main__":
    main()
