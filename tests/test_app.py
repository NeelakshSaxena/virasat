"""Run: venv\\Scripts\\python.exe -m unittest   (no Sarvam calls, no credits)"""

import io
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient
from PIL import Image

import app
import pipeline
import store
import voice


def picture():
    out = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(out, "PNG")
    return out.getvalue()


class AppTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.vault = Path(folder.name)
        self.fake = {}
        fakes = {
            "identify_language": "hi-IN", "to_english": "english", "private_probability": 0.1,
            "transcribe": ("कहानी", "hi-IN", [{"speaker": "0", "text": "कहानी"}]),
            "read_scan": "प्यारी मीना", "caption": "A tree.", "dictate": "सवाल?", "answer": "जवाब [1]",
            "narrate": "UklGRg==", "create_voice": "svc-1", "delete_voice": None, "agrees_to_cloning": 0.95,
        }
        for name, value in fakes.items():
            patch = mock.patch.object(pipeline, name, return_value=value)
            self.fake[name] = patch.start()
            self.addCleanup(patch.stop)
        self.fake["cloned_speech"] = mock.patch.object(
            pipeline, "cloned_speech", side_effect=lambda v, t, l, path: path.write_bytes(b"RIFF")
        ).start()
        for patch in (mock.patch.object(store, "VAULT", self.vault),
                      mock.patch.object(voice, "to_wav", side_effect=lambda s, t: t.write_bytes(b"RIFF"))):
            patch.start()
        self.addCleanup(mock.patch.stopall)
        self.client = TestClient(app.app)

    def add(self, **data):
        return self.client.post("/api/memories", data={"teller": "Dadi", "text": "कहानी", **data})

    def record(self, teller="Dadi"):
        return self.client.post("/api/memories", data={"teller": teller}, files={"file": ("s.wav", b"RIFF")}).json()

    def consent(self):
        return self.client.post("/api/voices", data={"person": "Dadi"}, files={"audio": ("c.webm", b"x")})

    def read(self, memory):
        return self.client.post(f"/api/memories/{memory['id']}/reading")

    def test_privacy_is_flagged_and_can_be_changed(self):
        self.fake["private_probability"].return_value = 0.9
        saved = self.add().json()
        self.assertTrue(saved["private"])
        self.client.patch(f"/api/memories/{saved['id']}", json={"private": False})
        self.assertFalse(self.client.get("/api/memories").json()[0]["private"])

    def test_other_sites_and_hosts_cannot_reach_it(self):
        res = self.client.post("/api/memories", data={"teller": "Dadi", "text": "x"},
                               headers={"origin": "https://evil.example"})
        self.assertEqual(res.status_code, 403)
        self.assertEqual(self.client.get("/api/memories", headers={"host": "evil.example"}).status_code, 400)

    def test_uploads_are_checked(self):
        for kind, name in (("story", "x.exe"), ("letter", "x.png")):
            res = self.client.post("/api/memories", data={"teller": "D", "kind": kind}, files={"file": (name, b"MZ")})
            self.assertEqual(res.status_code, 415)

    def test_missing_key_says_so(self):
        self.fake["identify_language"].side_effect = pipeline.MissingKey(pipeline.MISSING_KEY)
        reply = self.add()
        self.assertEqual(reply.status_code, 503)
        self.assertIn("SARVAM_API_KEY", reply.json()["detail"])
        with mock.patch.dict("os.environ", {"SARVAM_API_KEY": "  "}), mock.patch.object(pipeline, "load_dotenv"):
            with self.assertRaises(pipeline.MissingKey):
                pipeline.api_key()

    def test_recording_is_kept_when_sarvam_fails(self):
        self.fake["transcribe"].side_effect = RuntimeError("down")
        with self.assertLogs(level="ERROR"):
            res = self.client.post("/api/memories", data={"teller": "Dadi"}, files={"file": ("s.wav", b"RIFF")})
        self.assertEqual(res.status_code, 502)
        self.assertEqual(len(list(self.vault.glob("*.wav"))), 1)

    def test_letter_and_photo(self):
        for kind, expected in (("letter", "प्यारी मीना"), ("photo", "")):
            saved = self.client.post("/api/memories", data={"teller": "D", "kind": kind},
                                     files={"file": ("a.png", picture())}).json()
            self.assertEqual(saved["text"], expected)
            self.assertEqual(self.client.get(saved["file"]).headers["content-type"], "image/jpeg")

    def test_correction_retranslates(self):
        saved = self.add().json()
        self.fake["to_english"].return_value = "better"
        changed = self.client.patch(f"/api/memories/{saved['id']}", json={"text": "नया"}).json()
        self.assertEqual((changed["text"], changed["english"], changed["edited"]), ("नया", "better", True))

    def test_no_voice_without_clear_permission(self):
        self.fake["agrees_to_cloning"].return_value = 0.3
        self.assertEqual(self.consent().status_code, 422)
        self.fake["create_voice"].assert_not_called()
        self.assertEqual(list(self.vault.glob("*.*w*")), [])  # nothing recorded is kept

    def test_no_voice_when_two_people_speak(self):
        self.fake["transcribe"].return_value = ("yes", "hi-IN", [{"speaker": "0"}, {"speaker": "1"}])
        self.assertEqual(self.consent().status_code, 422)
        self.fake["create_voice"].assert_not_called()

    def test_cloned_voice_reads_only_their_own_recorded_words(self):
        mine, typed, other = self.record(), self.add().json(), self.record("Dada")
        self.assertEqual(self.read(mine).status_code, 403)  # no permission yet
        self.assertEqual(self.consent().status_code, 201)
        self.assertEqual(self.read(mine).status_code, 200)
        self.assertEqual(self.read(typed).status_code, 403)
        self.assertEqual(self.read(other).status_code, 403)

    def test_withdrawing_deletes_voice_and_audio(self):
        mine = self.record()
        self.consent()
        self.read(mine)
        self.assertEqual(self.client.delete("/api/voices/Dadi").status_code, 200)
        self.fake["delete_voice"].assert_called_once_with("svc-1")
        self.assertFalse(store.reading_path(mine["id"]).exists())
        self.assertEqual(list(self.vault.glob("consent-*")), [])
        self.assertEqual(self.read(mine).status_code, 403)

    def test_private_memories_never_reach_answers_or_the_book(self):
        self.fake["private_probability"].return_value = 0.9
        self.add(text="secret-words")
        self.fake["private_probability"].return_value = 0.1
        self.add(text="open-words <b>")
        self.client.post("/api/ask", data={"question": "?"})
        sent = self.fake["answer"].call_args.args[1]
        self.assertEqual([m["text"] for m in sent], ["open-words <b>"])
        page = self.client.get("/book").text
        self.assertNotIn("secret-words", page)
        self.assertIn("open-words &lt;b&gt;", page)

    def test_answer_without_a_source_is_withheld(self):
        self.add()
        self.fake["answer"].return_value = "something made up [7]"
        self.assertIsNone(self.client.post("/api/ask", data={"question": "?"}).json()["answer"])

    def test_first_version_vault_is_upgraded(self):
        with sqlite3.connect(self.vault / "virasat.db") as db:
            db.execute("CREATE TABLE memory (id TEXT PRIMARY KEY, created TEXT, teller TEXT, language TEXT, text TEXT,"
                       " english TEXT, turns TEXT, audio TEXT, private INTEGER, private_score REAL)")
            db.execute("INSERT INTO memory VALUES ('a','2026','Dadi','hi-IN','t','e','[]','a.wav',0,0.1)")
        db.close()
        item = self.client.get("/api/memories").json()[0]
        self.assertEqual((item["kind"], item["file"]), ("story", "/api/memories/a/file"))


class ChunkTest(unittest.TestCase):
    def test_pieces_fit_and_keep_every_word(self):
        text = "एक वाक्य। " * 500 + "x" * 5000
        pieces = pipeline.chunks(text, limit=100)
        self.assertTrue(all(0 < len(p) <= 100 for p in pieces))
        self.assertEqual("".join(pieces).replace(" ", ""), text.replace(" ", ""))


if __name__ == "__main__":
    unittest.main()
