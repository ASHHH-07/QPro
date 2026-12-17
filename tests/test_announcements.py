"""Validate clip boundaries and headroom in every bundled voice pack."""

import json
import wave
from array import array
from pathlib import Path
from unittest import TestCase

from your_turn import create_app


class AnnouncementTests(TestCase):
    def test_voice_packs(self):
        assets = Path(__file__).parents[1] / "your_turn/static/audio"
        languages = {p.stem for p in (assets.parent / "locales").glob("*.json")} | {"en"}
        self.assertEqual(languages, {p.stem for p in assets.glob("*.wav")})
        for lang in languages:
            with self.subTest(language=lang), wave.open(str(assets / f"{lang}.wav")) as sound:
                self.assertEqual((sound.getnchannels(), sound.getsampwidth()), (1, 2))
                offsets = json.loads((assets / f"{lang}.json").read_text())
                frames = [round(t * sound.getframerate()) for t in offsets]
                self.assertIn(len(frames), (15, 16))
                self.assertEqual(frames[0], 0)
                self.assertEqual(frames[-1], sound.getnframes())
                for start, end in zip(frames, frames[1:]):
                    self.assertGreater(end - start, sound.getframerate() * 0.12)
                    samples = array("h", sound.readframes(end - start))
                    self.assertEqual((samples[0], samples[-1]), (0, 0))
                    peak = max(map(abs, samples))
                    self.assertGreater(peak, 4096)
                    self.assertLess(peak, 30000)

    def test_preview_requires_no_operational_data(self):
        import tempfile

        with tempfile.TemporaryDirectory() as root:
            app = create_app(data_dir=root)
            response = app.test_client().get("/announcements")
            self.assertEqual(response.status_code, 200)
            self.assertIn('id="announcement-preview"', response.text)
            self.assertFalse(list(Path(root).glob("*.sqlite3")))
