# Architecture

One Python web app (FastAPI), one SQLite file, plain HTML and JavaScript pages. No build step.
The browser never sees the Sarvam key: every Sarvam call is made by the server.

```
browser (record, upload, listen)
        |
   FastAPI app ---- Sarvam APIs
        |
   data/  (SQLite, audio, scans, photos; never committed)
```

## What each feature calls

| Feature | Sarvam product |
|---|---|
| Story recording to transcript | Saaras v4 (batch, speaker labels) |
| Short spoken notes and questions | Dictate |
| Letter scan to text | Document AI (Sarvam Vision) |
| Translation, script and language detection | Mayura, Sarvam Translate |
| Private-memory flag | Sarvam Prism |
| Story titles, tags, Ask Dadi, family book | Sarvam 105B |
| Photo captions | Token Factory vision model (`gemma4`) |
| Narration | Bulbul v4 Flash |
| Dadi reads back | Instant Voice Cloning |

## Data

- `memory`: one story, letter or photo. Holds the original file, the text, its language, translations, a `private` flag and who added it.
- `consent`: who agreed to be cloned, the recording of them saying so, the date, and the voice ID.

## Rules the server enforces

1. **No clone without consent.** A voice is created only from a stored recording of the person agreeing. Withdrawing consent deletes the voice at Sarvam.
2. **The cloned voice reads only saved words.** It never speaks text a model wrote. "Ask Dadi" answers on screen (or in a standard Bulbul voice) and links to the memories it came from.
3. **Private memories stay out** of Ask Dadi, the family book and the public demo. Prism only suggests the flag; a person can change it.
4. **The public demo uses invented family data** and limits requests, so a stranger can't spend the credits.

## Not planned

- **Voice Agents:** needs a dashboard-built agent, and the documented browser setup exposes the API key. Revisit only if everything else is done.
- **Cowork:** no API found.
- **Dubbing:** nothing here needs it.
- **Accounts and multiple families:** one family per install.
