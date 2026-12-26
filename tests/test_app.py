"""Run: venv\\Scripts\\python.exe -m unittest   (no Sarvam calls, no credits)"""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

import app
import pipeline


class AppTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.vault = Path(folder.name)
        for target, value in [
            (mock.patch.object(app, "VAULT", self.vault), None),
            (mock.patch.object(pipeline, "identify_language", return_value="hi-IN"), None),
            (mock.patch.object(pipeline, "to_english", return_value="english"), None),
            (mock.patch.object(pipeline, "private_probability", return_value=0.9), None),
        ]:
            target.start()
            self.addCleanup(target.stop)
        self.client = TestClient(app.app)

    def add(self, **kwargs):
        return self.client.post("/api/memories", data={"teller": "Dadi", "text": "कहानी"}, **kwargs)

    def test_saved_flagged_and_privacy_can_be_changed(self):
        saved = self.add().json()
        self.assertTrue(saved["private"])
        self.client.patch(f"/api/memories/{saved['id']}", json={"private": False})
        self.assertFalse(self.client.get("/api/memories").json()[0]["private"])

    def test_other_sites_cannot_write(self):
        self.assertEqual(self.add(headers={"origin": "https://evil.example"}).status_code, 403)
        self.assertEqual(self.client.get("/api/memories").json(), [])

    def test_unknown_host_is_refused(self):
        self.assertEqual(self.client.get("/api/memories", headers={"host": "evil.example"}).status_code, 400)

    def test_rejects_non_audio_upload(self):
        res = self.client.post("/api/memories", data={"teller": "Dadi"}, files={"audio": ("x.exe", b"MZ")})
        self.assertEqual(res.status_code, 415)

    def test_recording_is_kept_when_sarvam_fails(self):
        with mock.patch.object(pipeline, "transcribe", side_effect=RuntimeError("down")):
            res = self.client.post("/api/memories", data={"teller": "Dadi"}, files={"audio": ("s.wav", b"RIFF")})
        self.assertEqual(res.status_code, 502)
        self.assertEqual(len(list(self.vault.glob("*.wav"))), 1)


class ChunkTest(unittest.TestCase):
    def test_pieces_fit_and_keep_every_word(self):
        text = "एक वाक्य। " * 500 + "x" * 5000
        pieces = pipeline.chunks(text, limit=100)
        self.assertTrue(all(0 < len(p) <= 100 for p in pieces))
        self.assertEqual("".join(pieces).replace(" ", ""), text.replace(" ", ""))


if __name__ == "__main__":
    unittest.main()
