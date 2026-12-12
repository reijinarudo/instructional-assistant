import json

from instructional_assistant.config import KeyStore, Settings


def test_settings_round_trip_without_keys(isolated_profile):
    s = Settings.load()
    assert s.engine == "realtime" and s.listen_mode == "open" and s.speak_answers  # product defaults
    s.update({"provider": "gemini", "speak_answers": 1, "pause_seconds": "2.0", "unknown": "x"})
    s.save()
    data = json.loads(Settings.path().read_text())
    assert data["provider"] == "gemini" and data["speak_answers"] is True and data["pause_seconds"] == 2.0
    assert "unknown" not in data
    assert not any("key" in k.lower() for k in data)
    assert str(Settings.path()).startswith(str(isolated_profile))


def test_env_file_overrides(isolated_profile):
    (isolated_profile / ".env").write_text("ASSISTANT_PROFILE=academic\nSPEAK_ANSWERS=true\n")
    s = Settings.load()
    assert s.profile == "academic" and s.speak_answers is True


def test_session_key_never_touches_disk(isolated_profile, monkeypatch):
    ks = KeyStore()
    monkeypatch.setattr(KeyStore, "_keyring", staticmethod(lambda: None))
    ks.set("openai", "sk-test-123", remember=False)
    assert ks.get("openai") == "sk-test-123"
    for f in isolated_profile.rglob("*"):
        if f.is_file():
            assert b"sk-test-123" not in f.read_bytes()


def test_remember_uses_credential_store(monkeypatch):
    store = {}

    class FakeKeyring:
        @staticmethod
        def set_password(service, user, pw):
            store[(service, user)] = pw

        @staticmethod
        def get_password(service, user):
            return store.get((service, user))

        @staticmethod
        def delete_password(service, user):
            store.pop((service, user), None)

    monkeypatch.setattr(KeyStore, "_keyring", staticmethod(lambda: FakeKeyring))
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    KeyStore().set("gemini", "g-key", remember=True)
    assert KeyStore().get("gemini", "GEMINI_API_KEY") == "g-key"
    KeyStore().set("gemini", "g-key", remember=False)
    assert KeyStore().get("gemini", "GEMINI_API_KEY") == ""
