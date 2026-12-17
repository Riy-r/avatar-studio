import tempfile
import unittest
import wave
from pathlib import Path

from worker.pipeline import tts


class SplitSentencesTests(unittest.TestCase):
    def test_short_text_stays_one_chunk(self):
        self.assertEqual(tts.split_sentences("مرحبا بكم."), ["مرحبا بكم."])

    def test_chunks_respect_limit_and_keep_all_words(self):
        text = " ".join(["جملة قصيرة تكفي."] * 60)
        chunks = tts.split_sentences(text, max_chars=50)
        self.assertTrue(all(len(c) <= 50 for c in chunks))
        self.assertEqual(" ".join(chunks).split(), text.split())

    def test_long_sentence_without_punctuation_is_split_on_spaces(self):
        text = " ".join(["كلمة"] * 100)
        chunks = tts.split_sentences(text, max_chars=40)
        self.assertTrue(all(len(c) <= 40 for c in chunks))
        self.assertEqual(" ".join(chunks).split(), text.split())

    def test_empty_text_gives_no_chunks(self):
        self.assertEqual(tts.split_sentences("   "), [])


class WavDurationTests(unittest.TestCase):
    def test_duration_matches_frame_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "one_second.wav"
            with wave.open(str(path), "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(16000)
                wav.writeframes(b"\x00\x00" * 16000)
            self.assertAlmostEqual(tts.wav_duration_seconds(path), 1.0)


if __name__ == "__main__":
    unittest.main()
