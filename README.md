# Virasat

A family memory vault (virasat: heritage), built for the Sarvam Year-End Hackathon, Open Initiative.

## Status

Early setup. The Sarvam API checkup passes; the app itself is not built yet.
See the [plan](docs/PLAN.md) and [architecture](docs/ARCHITECTURE.md).

## Planned

- Grandparents tell stories by voice.
- Old letters are scanned and translated.
- A cloned family voice reads them back, only after a recorded consent step.
- "Ask Dadi" questions and answers over the stories.
- Private memories are flagged.
- Photos are captioned and a family book is compiled.

## Sarvam checkup

`checkup.py` makes one small live call per Sarvam product and writes the results to [CHECKUP.md](CHECKUP.md).

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env   # then put your Sarvam API key in .env
.\venv\Scripts\python.exe checkup.py
```

The handwriting test renders its sample letter with the Windows font Ink Free.
Family recordings and scans stay in `data/`, which is never committed.
