"""Local provider settings: profile metadata in SQLite, keys in the OS store.

Keys are never returned to the browser, written to the repository, or
persisted in plaintext. A failing credential backend blocks saving rather
than degrading to a file.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path

from pydantic import SecretStr

from .models import ProviderProfile
from .store import connect

SERVICE_NAME = "AkiForensicsWorkbench"


class SettingsError(RuntimeError):
    pass


class CredentialStore:
    """OS keyring adapter. Injectable for tests and headless environments."""

    def __init__(self, service: str = SERVICE_NAME):
        self.service = service

    def _keyring(self):
        try:
            import keyring
            return keyring
        except Exception as exc:  # pragma: no cover - import guard
            raise SettingsError(
                "OS credential store is unavailable; install the workbench "
                "extra (keyring) before saving an API key") from exc

    def set(self, profile_id: uuid.UUID, api_key: str) -> None:
        try:
            self._keyring().set_password(self.service, str(profile_id), api_key)
        except Exception as exc:
            raise SettingsError(
                "could not write the API key to the OS credential store; "
                "nothing was saved") from exc

    def get(self, profile_id: uuid.UUID) -> SecretStr | None:
        try:
            value = self._keyring().get_password(self.service, str(profile_id))
        except Exception as exc:
            raise SettingsError(
                "could not read the API key from the OS credential store") from exc
        return SecretStr(value) if value else None

    def delete(self, profile_id: uuid.UUID) -> None:
        try:
            self._keyring().delete_password(self.service, str(profile_id))
        except Exception as exc:  # missing entry is not fatal
            if exc.__class__.__name__ == "PasswordDeleteError":
                return
            raise SettingsError("could not delete the stored API key") from exc


class SettingsStore:
    def __init__(self, data_dir: Path, credentials: CredentialStore | None = None):
        self.data_dir = Path(data_dir)
        self.credentials = credentials or CredentialStore()

    def get_provider(self) -> ProviderProfile | None:
        conn = connect(self.data_dir)
        try:
            row = conn.execute(
                "SELECT * FROM provider_profiles LIMIT 1").fetchone()
        finally:
            conn.close()
        if row is None:
            return None
        return ProviderProfile(
            profile_id=uuid.UUID(row["profile_id"]),
            base_url=row["base_url"], model_id=row["model_id"],
            text_capability=row["text_capability"],
            image_capability=row["image_capability"],
            updated_at=datetime.fromisoformat(row["updated_at"]))

    def save_provider(self, profile_id: uuid.UUID, base_url: str,
                      model_id: str, api_key: SecretStr | None,
                      text_capability: str = "unknown",
                      image_capability: str = "unknown") -> ProviderProfile:
        now = datetime.now(timezone.utc)
        if api_key is not None:
            # credential failure aborts before any metadata is written
            self.credentials.set(profile_id, api_key.get_secret_value())
        conn = connect(self.data_dir)
        try:
            with conn:
                conn.execute("DELETE FROM provider_profiles")
                conn.execute(
                    "INSERT INTO provider_profiles(profile_id, base_url,"
                    " model_id, text_capability, image_capability, updated_at)"
                    " VALUES (?,?,?,?,?,?)",
                    (str(profile_id), base_url, model_id, text_capability,
                     image_capability, now.isoformat()))
        finally:
            conn.close()
        return ProviderProfile(profile_id=profile_id, base_url=base_url,
                               model_id=model_id,
                               text_capability=text_capability,
                               image_capability=image_capability,
                               updated_at=now)

    def api_key(self, profile_id: uuid.UUID) -> SecretStr | None:
        return self.credentials.get(profile_id)
