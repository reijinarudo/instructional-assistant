"""The window. Uses pywebview, which shows the HTML interface in ui/ through the
WebView2 component built into Windows 10 and 11."""

from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path

import webview

from . import APP_NAME, __version__
from .assistant import Assistant
from .config import list_profiles, resource_dir
from .library import SUPPORTED_EXTENSIONS
from .providers import LOCAL_SERVER_EXAMPLES, PROVIDERS, get_provider, privacy_summary
from .speech import WindowsVoice


class Api:
    """Methods the interface calls through window.pywebview.api."""

    def __init__(self):
        self._window: webview.Window | None = None
        self._closing = False
        self._assistant = Assistant(self._emit)

    # ---------- Python -> page ----------

    def _emit(self, event: str, data: dict):
        if self._window is None or self._closing:
            return
        try:
            self._window.evaluate_js(f"window.IA && IA.on({json.dumps(event)}, {json.dumps(data)})")
        except Exception:
            pass  # window closing

    # ---------- page -> Python ----------

    def get_state(self) -> dict:
        s = self._assistant.settings
        keys = self._assistant.keys
        return {
            "version": __version__,
            "app_name": APP_NAME,
            "settings": s.__dict__,
            "providers": [
                {
                    "id": p.id,
                    "label": p.label,
                    "default_model": p.default_model,
                    "base_url": p.base_url,
                    "needs_key": p.needs_key,
                    "editable_url": p.editable_url,
                    "is_local": p.is_local,
                    "cloud_speech": p.cloud_speech,
                    "key_url": p.key_url,
                    "has_key": bool(keys.get(p.id, p.key_env)) if p.needs_key else True,
                    "remembered": keys.is_remembered(p.id) if p.needs_key else False,
                }
                for p in PROVIDERS.values()
            ],
            "local_examples": LOCAL_SERVER_EXAMPLES,
            "privacy": privacy_summary(s),
            "profiles": list_profiles(),
            "windows_voices": WindowsVoice.voices(),
            "extensions": sorted(SUPPORTED_EXTENSIONS),
        }

    def save_settings(self, data: dict) -> dict:
        self._assistant.apply_settings(data)
        if self._window is not None:
            self._window.on_top = bool(self._assistant.settings.keep_on_top)
        return self.get_state()

    def set_key(self, provider_id: str, key: str, remember: bool) -> dict:
        self._assistant.keys.set(provider_id, key, bool(remember))
        return self.get_state()

    def test_connection(self) -> str:
        return self._assistant.check_connection()

    def choose_folder(self) -> str:
        result = self._window.create_file_dialog(webview.FileDialog.FOLDER)
        if not result:
            return ""
        folder = result[0] if isinstance(result, (list, tuple)) else str(result)
        self.use_folder(folder)
        return folder

    def use_folder(self, folder: str) -> None:
        p = Path(folder)
        if p.is_file():
            p = p.parent
        self._assistant.apply_settings({"documents_folder": str(p) if folder else ""})

    def reindex(self) -> None:
        self._assistant.open_library()

    def open_document(self, path: str) -> None:
        if path and Path(path).exists() and sys.platform == "win32":
            os.startfile(path)  # noqa: S606  opens with the user's own PDF reader

    def start(self) -> None:
        self._assistant.start()

    def stop(self) -> None:
        self._assistant.stop()

    def talk_down(self) -> None:
        self._assistant.talk_pressed()

    def talk_up(self) -> None:
        self._assistant.talk_released()

    def ask(self, text: str) -> None:
        self._assistant.ask_text(text)

    def speak_last(self, text: str) -> None:
        threading.Thread(target=self._assistant._maybe_speak_forced, args=(text,), daemon=True).start()

    def stop_speaking(self) -> None:
        self._assistant.stop_speaking()

    def finish_first_run(self) -> None:
        self._assistant.apply_settings({"first_run_done": True})


def _on_loaded(window: webview.Window, api: Api):
    from webview.dom import DOMEventHandler

    def on_drop(event):
        files = (event.get("dataTransfer") or {}).get("files") or []
        for f in files:
            path = f.get("pywebviewFullPath")
            if path:
                api.use_folder(path)
                api._emit("folder_dropped", {"folder": str(Path(path) if Path(path).is_dir() else Path(path).parent)})
                return

    window.dom.document.events.dragover += DOMEventHandler(lambda e: None, True, True)
    window.dom.document.events.drop += DOMEventHandler(on_drop, True, True)
    api._assistant.open_library()


def main():
    api = Api()
    s = api._assistant.settings
    ui = resource_dir() / "ui" / "index.html"
    window = webview.create_window(
        s.window_title or APP_NAME,
        url=str(ui),
        js_api=api,
        width=460,
        height=660,
        min_size=(380, 560),
        background_color="#0d1117",
        on_top=bool(s.keep_on_top),
    )
    api._window = window
    window.events.loaded += lambda: _on_loaded(window, api)
    def on_closing():
        # Nothing may update the window from here on: the window thread is busy closing, and a
        # page update would wait for it forever. Stop the work in the background.
        api._closing = True
        threading.Thread(target=api._assistant.shutdown, daemon=True).start()

    window.events.closing += on_closing
    webview.start(private_mode=True, debug=bool(os.getenv("IA_DEBUG")))
    # Indexing, speech recognition, and audio threads may still be finishing a step; the window
    # is gone, and nothing is left to save, so end the process now.
    api._assistant.shutdown()
    os._exit(0)


if __name__ == "__main__":
    main()
