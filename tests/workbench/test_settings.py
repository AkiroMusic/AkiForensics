"""Settings tests (Task 5): keys never in SQLite, failure blocks saving."""

from __future__ import annotations

import sys
import tempfile
import unittest
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from akiforensics.workbench.settings import (SettingsError, SettingsStore)  # noqa: E402


class FakeCredentials:
    def __init__(self, fail=False):
        self.fail = fail
        self.values = {}

    def set(self, profile_id, api_key):
        if self.fail:
            raise SettingsError("credential store unavailable")
        self.values[str(profile_id)] = api_key

    def get(self, profile_id):
        from pydantic import SecretStr
        value = self.values.get(str(profile_id))
        return SecretStr(value) if value else None

    def delete(self, profile_id):
        self.values.pop(str(profile_id), None)


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.data = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _store(self, creds):
        return SettingsStore(self.data, credentials=creds)

    def test_profile_roundtrip_without_key_material(self):
        creds = FakeCredentials()
        store = self._store(creds)
        pid = uuid.uuid4()
        from pydantic import SecretStr
        store.save_provider(pid, "https://api.example.test/v1", "model-x",
                            SecretStr("sk-secret-value"))
        profile = store.get_provider()
        self.assertEqual(profile.model_id, "model-x")
        db_bytes = b""
        for p in self.data.glob("workbench.sqlite3*"):
            db_bytes += p.read_bytes()
        self.assertNotIn(b"sk-secret-value", db_bytes)
        self.assertEqual(store.api_key(pid).get_secret_value(), "sk-secret-value")

    def test_keyring_failure_does_not_store_plaintext(self):
        creds = FakeCredentials(fail=True)
        store = self._store(creds)
        from pydantic import SecretStr
        with self.assertRaises(SettingsError):
            store.save_provider(uuid.uuid4(), "https://api.example.test/v1",
                                "model-x", SecretStr("sk-secret-value"))
        self.assertIsNone(store.get_provider())
        db_files = list(self.data.glob("workbench.sqlite3*"))
        blob = b"".join(p.read_bytes() for p in db_files)
        self.assertNotIn(b"sk-secret-value", blob)


if __name__ == "__main__":
    unittest.main()
