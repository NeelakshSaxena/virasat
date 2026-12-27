# Virasat

A family memory vault (virasat: heritage), built for the Sarvam Year-End Hackathon, Open Initiative.

## What works

- **Stories:** record, upload or write one. It is transcribed with speaker labels, translated and checked for privacy.
- **Letters:** a picture of a page becomes text and a translation.
- **Photos:** get a machine-written caption; location data in the file is removed.
- **Family voices:** the person records their permission, and only then can their own recorded or handwritten words be read in their voice. Withdrawing deletes the voice at Sarvam.
- **Ask your family:** type or speak a question. The answer cites the memories it came from, or says nobody has told that story.
- **Family book:** a printable page of everything that is not private.

Words heard or read wrongly can be corrected on screen. See the [plan](docs/PLAN.md), [architecture](docs/ARCHITECTURE.md) and [data and results](docs/DATA.md).

It runs on your own computer with no sign-in. Anyone who can use that computer can see private memories.

## Run it

Needs Python 3.11 and [ffmpeg](https://ffmpeg.org) (for voice permission recordings).

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env   # then put your Sarvam API key in .env
.\venv\Scripts\python.exe -m uvicorn app:app
```

On macOS or Linux:

```bash
python3 -m venv venv
venv/bin/python -m pip install -r requirements.txt
cp .env.example .env   # then put your Sarvam API key in .env
venv/bin/python -m uvicorn app:app
```

Open http://127.0.0.1:8000. Without a key the page still opens, and saving a memory tells you the key is missing. With the app running, `scripts/seed_demo.py` adds the invented family, including a
synthetic permission recording. No real person's voice is used.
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
