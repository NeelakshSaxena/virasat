# Virasat

A family memory vault (virasat: heritage), built for the Sarvam Year-End Hackathon, Open Initiative.

## Status

Stories work: record, upload or write one and it is transcribed, translated and checked for privacy.
Letters, the cloned voice, Ask Dadi and the family book are not built yet.
See the [plan](docs/PLAN.md), [architecture](docs/ARCHITECTURE.md) and [data and results](docs/DATA.md).

## Planned

- Grandparents tell stories by voice.
- Old letters are scanned and translated.
- A cloned family voice reads them back, only after a recorded consent step.
- "Ask Dadi" questions and answers over the stories.
- Private memories are flagged.
- Photos are captioned and a family book is compiled.

## Run it

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env   # then put your Sarvam API key in .env
.\venv\Scripts\python.exe -m uvicorn app:app
```

Open http://127.0.0.1:8000. With the app running, `scripts/seed_demo.py` adds the invented family.
Tests (no credits): `.\venv\Scripts\python.exe -m unittest`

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
