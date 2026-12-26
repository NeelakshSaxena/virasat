# Data and results

## What we use

| Data | Source | Licence | In the repo? |
|---|---|---|---|
| Family stories and letter | Written for this project; an invented family | Ours | Yes, `sample/family.json` |
| Story and permission audio | Spoken by Bulbul | Generated | No |
| Demo letter and picture | Drawn by `scripts/seed_demo.py` | Ours | No |
| Hindi speech with transcripts | [google/fleurs](https://huggingface.co/datasets/google/fleurs) | CC-BY 4.0 | No |
| English handwriting lines | [Teklia/IAM-line](https://huggingface.co/datasets/Teklia/IAM-line) | Card says MIT; the original IAM database is for non-commercial research | No |
| Hindi handwritten words | [Yashaswin13/Hindi_handwritten_dataset](https://huggingface.co/datasets/Yashaswin13/Hindi_handwritten_dataset) | None stated: local testing only | No |

Get the samples with `scripts/fetch_samples.py`, score them with `scripts/evaluate.py`.
Nobody in a downloaded dataset is ever voice-cloned.

## Results, Dec 26

Small samples: read these as a first check, not a benchmark.

| Test | Result |
|---|---|
| Saaras v4 on 6 real Hindi clips | 3.9% character errors on average (some are only number formatting) |
| Speaker labels, one woman then one man | 2 speakers found, correct |
| Speaker labels, two Bulbul voices | Merged into 1 speaker |
| Sarvam Vision on 4 English handwritten lines | 1.1% character errors on average |
| Sarvam Vision on 4 Hindi handwritten words | 3 of 4 correct; all four were the same word |
| Prism private flag on 4 invented stories | Flagged only the secret (0.97; others at most 0.03) |
| Voice permission: a clear yes, then a clear no (both synthetic) | Accepted, then refused |
| Ask Dadi: 2 answerable, 1 about a private memory, 1 never told | 2 answered with the right source, 2 correctly unanswered |
| Ask by voice (synthetic Hindi question) | Heard and answered correctly |

Sarvam 105B counts its hidden reasoning against `max_tokens`: at 2,000 it returned nothing for
some questions, so answers are given 8,000.

## Translation is not always faithful

On the story "I sold my gold bangles for your father's studies", `sarvam-translate:v1` wrote
"gold chain to buy books". `mayura:v1` kept the bangles but called the father "she" in the last
sentence. The app uses Mayura where it can, labels translations as machine-made, and always shows
the original words first.
