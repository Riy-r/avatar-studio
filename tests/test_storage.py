import tempfile
import unittest
from pathlib import Path

from app.services.storage import LocalStorage, validate_key


class KeyValidationTests(unittest.TestCase):
    def test_accepts_normal_keys(self):
        self.assertEqual(validate_key("jobs/abc/output.mp4"), "jobs/abc/output.mp4")

    def test_rejects_traversal_and_absolute_keys(self):
        for bad in ["", "/etc/passwd", "jobs/../secret", "jobs//x", "jobs/./x", "a\\b"]:
            with self.subTest(key=bad):
                with self.assertRaises(ValueError):
                    validate_key(bad)


class LocalStorageTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.storage = LocalStorage(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_put_then_read_roundtrip(self):
        self.storage.put("avatars/a1/1.jpg", b"data")
        self.assertEqual(self.storage.read("avatars/a1/1.jpg"), b"data")
        self.assertEqual(self.storage.local_copy("avatars/a1/1.jpg").read_bytes(), b"data")

    def test_missing_file_raises_file_not_found(self):
        with self.assertRaises(FileNotFoundError):
            self.storage.read("jobs/none/output.mp4")

    def test_keys_cannot_escape_root(self):
        with self.assertRaises(ValueError):
            self.storage.put("../outside.txt", b"x")
        self.assertFalse((Path(self._tmp.name).parent / "outside.txt").exists())


if __name__ == "__main__":
    unittest.main()
