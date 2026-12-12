"""Settings and API keys.

Settings are saved as JSON in the user's own profile folder
(%APPDATA%\\InstructionalAssistant on Windows). API keys are never written to
that file. A key is kept in memory for the session, or, if the user ticks
"Remember this key", in the operating system's credential store (Windows
Credential Manager) through the keyring package. A .env file is still read for
people who prefer it.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from dotenv import load_dotenv

APP_FOLDER = "InstructionalAssistant"
KEYRING_SERVICE = "InstructionalAssistant"


def user_config_dir() -> Path:
    base = os.getenv("APPDATA") or str(Path.home() / ".config")
    return Path(base) / APP_FOLDER


def user_data_dir() -> Path:
    base = os.getenv("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    return Path(base) / APP_FOLDER


def resource_dir() -> Path:
    """Folder holding profiles/ and ui/ (inside the .exe when packaged)."""
    if getattr(sys, "_MEIPASS", None):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent


def app_root() -> Path:
    """Folder the user launched from: next to the .exe, or the repository root."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


@dataclass
class Settings:
    # Where answers come from
    provider: str = "openai"  # id in providers.PROVIDERS
    model: str = ""  # blank = provider default
    base_url: str = ""  # used by "custom" and "local"
    engine: str = "realtime"  # pipeline | realtime
    realtime_url: str = ""  # blank = OpenAI; or a local server such as ws://host:8765/v1
    realtime_model: str = ""
    # Speech
    speech_to_text: str = "local"  # local | cloud
    whisper_model: str = "base.en"
    voice_engine: str = "windows"  # windows | kokoro | cloud
    voice: str = ""  # blank = engine default
    speak_answers: bool = True  # text-first mode only; live voice always speaks
    listen_mode: str = "open"  # open (listen to the class) | push_to_talk
    assistant_name: str = "Assistant"  # in open listening, answer only when this name is heard
    pause_seconds: float = 1.6
    # Documents
    documents_folder: str = ""
    documents_only: bool = True  # answer only from documents when a folder is set
    # Window and teaching profile
    profile: str = "automation"
    window_title: str = "Instructional Assistant"
    keep_on_top: bool = False
    first_run_done: bool = False

    # ---------- persistence ----------

    @classmethod
    def path(cls) -> Path:
        return user_config_dir() / "settings.json"

    @classmethod
    def load(cls) -> "Settings":
        s = cls()
        p = cls.path()
        if p.exists():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                names = {f.name for f in fields(cls)}
                for k, v in data.items():
                    if k in names:
                        setattr(s, k, v)
            except Exception:
                pass  # a damaged settings file falls back to defaults
        s.apply_env()
        return s

    def save(self) -> None:
        p = self.path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")

    def apply_env(self) -> None:
        """Values in .env or the environment override saved settings (v1 compatibility)."""
        load_dotenv(Path.cwd() / ".env")
        load_dotenv(app_root() / ".env")
        mapping = {
            "ASSISTANT_PROVIDER": "provider",
            "ASSISTANT_MODEL": "model",
            "ASSISTANT_BASE_URL": "base_url",
            "ASSISTANT_ENGINE": "engine",
            "REALTIME_URL": "realtime_url",
            "REALTIME_MODEL": "realtime_model",
            "ASSISTANT_VOICE": "voice",
            "ASSISTANT_PROFILE": "profile",
            "WINDOW_TITLE": "window_title",
            "DOCUMENTS_FOLDER": "documents_folder",
            "LISTEN_MODE": "listen_mode",
            "ASSISTANT_NAME": "assistant_name",
        }
        for env, attr in mapping.items():
            val = os.getenv(env, "").strip()
            if val:
                setattr(self, attr, val)
        speak = os.getenv("SPEAK_ANSWERS", "").strip().lower()
        if speak in ("1", "true", "yes", "on"):
            self.speak_answers = True
        elif speak in ("0", "false", "no", "off"):
            self.speak_answers = False

    def update(self, data: dict) -> None:
        names = {f.name: f for f in fields(self)}
        for k, v in data.items():
            if k not in names:
                continue
            current = getattr(self, k)
            if isinstance(current, bool):
                v = bool(v)
            elif isinstance(current, float):
                v = float(v)
            elif isinstance(current, str):
                v = str(v).strip()
            setattr(self, k, v)


# ============================================================
# API keys
# ============================================================


class KeyStore:
    """Session keys in memory; optional storage in the OS credential store. Never plain text on disk."""

    def __init__(self):
        self._session: dict[str, str] = {}

    @staticmethod
    def _keyring():
        try:
            import keyring

            return keyring
        except Exception:
            return None

    def get(self, provider_id: str, env_var: str = "") -> str:
        if provider_id in self._session:
            return self._session[provider_id]
        if env_var and os.getenv(env_var, "").strip():
            return os.getenv(env_var, "").strip()
        kr = self._keyring()
        if kr:
            try:
                return kr.get_password(KEYRING_SERVICE, provider_id) or ""
            except Exception:
                return ""
        return ""

    def set(self, provider_id: str, key: str, remember: bool) -> None:
        key = key.strip()
        self._session[provider_id] = key
        kr = self._keyring()
        if not kr:
            return
        try:
            if remember and key:
                kr.set_password(KEYRING_SERVICE, provider_id, key)
            else:
                kr.delete_password(KEYRING_SERVICE, provider_id)
        except Exception:
            pass

    def is_remembered(self, provider_id: str) -> bool:
        kr = self._keyring()
        if not kr:
            return False
        try:
            return bool(kr.get_password(KEYRING_SERVICE, provider_id))
        except Exception:
            return False


def load_profile(name: str) -> str:
    folder = resource_dir() / "profiles"
    user_folder = user_config_dir() / "profiles"  # people can add their own profiles here
    for base in (user_folder, app_root() / "profiles", folder):
        path = base / f"{name}.md"
        if path.exists():
            return path.read_text(encoding="utf-8")
    raise FileNotFoundError(f"Profile '{name}' not found.")


def list_profiles() -> list[str]:
    names = set()
    for base in (user_config_dir() / "profiles", app_root() / "profiles", resource_dir() / "profiles"):
        if base.is_dir():
            names.update(p.stem for p in base.glob("*.md"))
    return sorted(names)
