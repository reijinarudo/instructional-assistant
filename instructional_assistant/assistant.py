"""Coordinates listening, document search, answering, and speaking.

The window calls the public methods; progress comes back through `emit(event, data)`.
Every step runs off the window's thread, and every failure turns into a message
in the window, so a lesson can continue if the assistant stops working.
"""

from __future__ import annotations

import threading
import time
from typing import Callable

import numpy as np

from . import answers
from .audio import Player, Recorder
from .config import KeyStore, Settings, load_profile, user_data_dir
from .library import DocumentLibrary, Embedder, describe_sources
from .providers import ChatError, get_provider, make_chat_client
from .speech import KokoroVoice, LocalWhisper, OpenAITranscriber, WindowsVoice, speak_text

MIC_RATE = 16000

SILENT_TOKEN = "[silent]"
OPEN_LISTENING_RULE = (
    "You hear everything said in the room. If this text is not a question or request addressed to you, "
    f"reply with exactly {SILENT_TOKEN} and nothing else."
)


class Assistant:
    def __init__(self, emit: Callable[[str, dict], None]):
        self.emit = emit
        self.settings = Settings.load()
        self.keys = KeyStore()
        self.data_dir = user_data_dir()
        self.library: DocumentLibrary | None = None
        self.embedder = Embedder(self.data_dir / "models" / "embeddings")
        self._whisper: LocalWhisper | None = None
        self.recorder: Recorder | None = None
        self.realtime = None
        self.player = Player(on_level=self._speak_level)
        self.state = "idle"
        self._busy = threading.Lock()
        self._indexing = None  # the library being indexed right now
        # Recent speech heard in open listening, kept in memory only, never saved.
        self._heard: list[tuple[float, str]] = []
        self._stop_speaking = threading.Event()
        self._last_level_sent = 0.0

    @property
    def profile_text(self) -> str:
        return load_profile(self.settings.profile)

    # ============================================================
    # State helpers
    # ============================================================

    def set_state(self, state: str, note: str = ""):
        self.state = state
        self.emit("state", {"state": state, "note": note})

    def _level(self, lvl: float):
        now = time.monotonic()
        if now - self._last_level_sent > 0.04:  # about 25 updates per second
            self._last_level_sent = now
            self.emit("level", {"value": round(lvl, 3)})

    def _speak_level(self, lvl: float):
        self._level(lvl)

    # ============================================================
    # Documents
    # ============================================================

    def open_library(self, folder: str | None = None):
        folder = folder if folder is not None else self.settings.documents_folder
        if not folder:
            self.library = None
            self.emit("library", {"folder": "", "message": "No document folder. Answers come from general knowledge."})
            return

        def work():
            self.emit("library", {"folder": folder, "message": "Indexing documents...", "busy": True})
            lib = DocumentLibrary(folder, self.data_dir, self.embedder)
            if self._indexing is not None:
                self._indexing.cancelled.set()  # a newer folder choice replaces an unfinished one
            self._indexing = lib

            def partial(l):
                self.library = l
                self.emit(
                    "library",
                    {"folder": folder, "message": f"{l.status.documents} documents ready so far; still indexing", "busy": True},
                )

            try:
                status = lib.refresh(
                    progress=lambda m: self.emit("library", {"folder": folder, "message": m, "busy": True}),
                    on_partial=partial,
                )
            except Exception as e:
                self.emit("library", {"folder": folder, "message": f"Indexing failed: {e}"})
                return
            if lib.cancelled.is_set():
                return
            self.library = lib
            self.emit(
                "library",
                {
                    "folder": folder,
                    "message": status.message,
                    "skipped": status.skipped,
                    "documents": lib.documents(),
                    "semantic": status.semantic,
                },
            )

        threading.Thread(target=work, daemon=True).start()

    # ============================================================
    # Listening
    # ============================================================

    def start(self):
        """Start listening with the current settings."""
        if self.recorder and self.recorder.running:
            return
        s = self.settings
        try:
            self.profile_text
        except FileNotFoundError as e:
            self.emit("error", {"message": str(e)})
            return

        if s.engine == "realtime":
            from .realtime import RealtimeEngine

            key = ""
            if not s.realtime_url.strip():
                key = self.keys.get("openai", "OPENAI_API_KEY")
                if not key:
                    self.emit("error", {"message": "Live voice conversation through OpenAI needs an OpenAI API key. Open Settings."})
                    return
            self.realtime = RealtimeEngine(s, key, self.profile_text, self.library, self._realtime_event, self._level)
            self.realtime.start()
            if self.realtime.text_turns:
                # Local speech server: transcribe here, search here, send text; the server speaks.
                self.recorder = Recorder(MIC_RATE, on_level=self._level, on_utterance=self._on_utterance)
                if s.speech_to_text == "local":
                    threading.Thread(target=self._warm_whisper, daemon=True).start()
            else:
                self.recorder = Recorder(MIC_RATE, on_level=self._level, on_block=self.realtime.send_audio)
        else:
            self.recorder = Recorder(MIC_RATE, on_level=self._level, on_utterance=self._on_utterance)
            if s.speech_to_text == "local":
                threading.Thread(target=self._warm_whisper, daemon=True).start()

        self.recorder.mode = s.listen_mode
        self.recorder.pause_seconds = s.pause_seconds
        try:
            self.recorder.start()
        except Exception as e:
            self.emit("error", {"message": f"Microphone could not start: {e}"})
            self.stop()
            return
        self.set_state("listening" if s.listen_mode == "open" else "ready")

    def shutdown(self):
        """The window is closing: stop indexing, listening, and speaking."""
        if self._indexing is not None:
            self._indexing.cancelled.set()
        try:
            self.stop()
        except Exception:
            pass

    def _question_started(self):
        if self._indexing is not None:
            self._indexing.questions_waiting.set()

    def _question_done(self):
        if self._indexing is not None:
            self._indexing.questions_waiting.clear()

    def stop(self):
        self._heard = []
        if self.recorder:
            self.recorder.stop()
            self.recorder = None
        if self.realtime:
            self.realtime.stop()
            self.realtime = None
        self.stop_speaking()
        self.set_state("idle")

    def talk_pressed(self):
        if not self.recorder:
            self.start()
        if not self.recorder:
            return
        self.stop_speaking()
        self.recorder.press()
        self.set_state("hearing")

    def talk_released(self):
        if not self.recorder:
            return
        audio = self.recorder.release()
        if self.realtime and not self.realtime.text_turns:
            self.realtime.finish_turn()
            self.set_state("thinking")
            return
        if audio.size < MIC_RATE * 0.3:
            self.set_state("ready", "Hold the button (or the space bar) while you ask.")
            return
        self._on_utterance(audio, addressed=True)

    def _warm_whisper(self):
        try:
            self.emit("status", {"message": "Loading speech recognition..."})
            self._get_whisper().load()
            self.emit("status", {"message": f"Speech recognition ready ({self._whisper.device})."})
        except Exception as e:
            self.emit("error", {"message": f"Speech recognition could not load: {e}"})

    def _get_whisper(self) -> LocalWhisper:
        if self._whisper is None or self._whisper.model_size != self.settings.whisper_model:
            self._whisper = LocalWhisper(self.settings.whisper_model, self.data_dir / "models" / "whisper")
        return self._whisper

    # ============================================================
    # Pipeline: speech -> text -> documents -> answer -> voice
    # ============================================================

    def _on_utterance(self, audio: np.ndarray, addressed: bool = False):
        threading.Thread(target=self._handle_audio, args=(audio, addressed), daemon=True).start()

    def _handle_audio(self, audio: np.ndarray, addressed: bool):
        if not self._busy.acquire(blocking=False):
            return  # already answering; ignore overlapping speech
        self._question_started()
        try:
            open_listening = self.settings.listen_mode == "open" and not addressed
            if not open_listening:
                self.set_state("thinking", "Transcribing...")
            try:
                question = self._transcribe(audio)
            except Exception as e:
                self.emit("error", {"message": f"Speech recognition failed: {e}"})
                return
            if not question:
                return
            context = ""
            if self.settings.listen_mode == "open" and not addressed:
                asked = answers.addressed_question(question, self.settings.assistant_name)
                if asked is None:
                    self._remember(question)  # class speech: keep for context, do not answer
                    return
                context = self.recent_speech()
                self._remember(question)
                question = asked
                self.set_state("thinking")
            if self.realtime and self.realtime.text_turns:
                self.realtime.ask(question, context)
                return
            self.emit("question", {"text": question})
            self._answer(question, True, context)
        finally:
            self._question_done()
            self._busy.release()
            if self.recorder:
                self.recorder.paused = False
                if not (self.realtime and self.realtime.text_turns):  # the server reports its own states
                    self.set_state("listening" if self.settings.listen_mode == "open" else "ready")
            else:
                self.set_state("idle")

    def ask_text(self, question: str):
        """A typed question from the window."""
        question = question.strip()
        if not question:
            return

        def work():
            if not self._busy.acquire(blocking=False):
                self.emit("status", {"message": "Still answering the last question."})
                return
            self._question_started()
            try:
                if self.realtime and self.realtime.text_turns:
                    self.realtime.ask(question)
                    return
                self.emit("question", {"text": question})
                self._answer(question, addressed=True)
            finally:
                self._question_done()
                self._busy.release()
                if self.recorder:
                    self.set_state("listening" if self.settings.listen_mode == "open" else "ready")
                else:
                    self.set_state("idle")

        threading.Thread(target=work, daemon=True).start()

    def _transcribe(self, audio: np.ndarray) -> str:
        s = self.settings
        provider = get_provider(s.provider)
        if s.speech_to_text == "cloud" and provider.cloud_speech:
            return OpenAITranscriber(self.keys.get(provider.id, provider.key_env)).transcribe(audio)
        return self._get_whisper().transcribe(audio)

    # ---------- what the class just heard ----------

    CONTEXT_SECONDS = 180
    CONTEXT_CHARS = 2000

    def _remember(self, text: str):
        now = time.time()
        self._heard.append((now, text))
        self._heard = [(t, x) for t, x in self._heard if now - t <= self.CONTEXT_SECONDS]

    def recent_speech(self) -> str:
        now = time.time()
        text = " ".join(x for t, x in self._heard if now - t <= self.CONTEXT_SECONDS)
        return text[-self.CONTEXT_CHARS :]

    def _answer(self, question: str, addressed: bool, context: str = ""):
        try:
            self._answer_inner(question, addressed, context)
        except Exception as e:  # never let a failure stop the window
            self.emit("error", {"message": f"Could not answer: {e}"})

    def _answer_inner(self, question: str, addressed: bool, context: str = ""):
        s = self.settings
        use_docs = bool(self.library and s.documents_folder)
        passages = self.library.search(question) if use_docs else []
        if use_docs and not passages and context:
            # A short question such as "what does that mean?" refers to what was just said.
            passages = self.library.search(context[-300:] + " " + question)
        sources = describe_sources(passages)

        if use_docs and s.documents_only and not passages and addressed:
            text = answers.NOT_FOUND
            self.emit("answer_done", {"text": text, "sources": [], "not_found": True})
            self._maybe_speak(text)
            return

        self.set_state("thinking", "Finding the answer...")
        system, messages = answers.build_request(
            self.profile_text, question, passages, use_docs and (s.documents_only or bool(passages)), context
        )
        if not addressed:
            system += "\n\n" + OPEN_LISTENING_RULE
        try:
            client = make_chat_client(s, self.keys)
            text = ""
            for piece in client.stream(system, messages):
                text += piece
                if not text.startswith("[") or len(text) > len(SILENT_TOKEN):
                    self.emit("answer_delta", {"text": text})
        except ChatError as e:
            self.emit("error", {"message": str(e)})
            return
        text = text.strip()
        if SILENT_TOKEN in text and len(text) <= len(SILENT_TOKEN) + 2:
            self.emit("answer_cancel", {})
            return
        self.emit(
            "answer_done",
            {"text": text, "sources": sources if not answers.is_not_found(text) else [], "not_found": answers.is_not_found(text)},
        )
        self._maybe_speak(text)

    def _maybe_speak(self, text: str):
        if self.settings.speak_answers and text:
            self._speak(text)
        elif text:
            self._chime()

    def _chime(self):
        """A short two-note tone so the instructor knows a text answer is on screen."""
        rate = 24000
        t = np.arange(int(rate * 0.12)) / rate
        fade = np.minimum(1.0, np.minimum(t, t[::-1]) / 0.02)
        notes = [0.18 * np.sin(2 * np.pi * f * t) * fade for f in (660.0, 880.0)]
        tone = np.concatenate([notes[0], np.zeros(int(rate * 0.04)), notes[1]]).astype(np.float32)
        threading.Thread(target=lambda: self.player.play(tone, rate), daemon=True).start()

    def _maybe_speak_forced(self, text: str):
        """The instructor pressed "Read aloud" on an answer shown as text."""
        if text:
            self._speak(text)
            if self.recorder:
                self.recorder.paused = False
                self.set_state("listening" if self.settings.listen_mode == "open" else "ready")
            else:
                self.set_state("idle")

    def _speak(self, text: str):
        s = self.settings
        if s.voice_engine == "kokoro":
            engine = KokoroVoice(self.data_dir / "models" / "kokoro", s.voice)
            problem = engine.missing()
            if problem:
                self.emit("error", {"message": f"Kokoro voice unavailable ({problem}). Using the Windows voice."})
                engine = WindowsVoice()
        else:
            engine = WindowsVoice(s.voice)
        self._stop_speaking.clear()
        if self.recorder:
            self.recorder.paused = True  # do not hear ourselves
        self.set_state("speaking")
        try:
            speak_text(engine, text, self.player, should_stop=self._stop_speaking.is_set)
        except Exception as e:
            self.emit("error", {"message": f"Speaking failed: {e}"})

    def stop_speaking(self):
        self._stop_speaking.set()
        self.player.stop()
        if self.realtime:
            self.realtime.player.clear()

    # ============================================================
    # Realtime engine events
    # ============================================================

    def _realtime_event(self, event: str, data: dict):
        if event == "state":
            state = data["state"]
            if state == "listening" and self.settings.listen_mode != "open":
                state = "ready"
            self.set_state(state)
        elif event == "connected":
            self.emit("status", {"message": f"Connected to {data.get('where')}."})
        elif event == "disconnected":
            if self.recorder:
                self.recorder.stop()
                self.recorder = None
            self.set_state("idle")
        else:
            self.emit(event, data)
            if event == "answer_done" and data.get("not_found") and data.get("text"):
                self._chime()  # answered on this computer without the server, so nothing is spoken

    # ============================================================
    # Settings and keys
    # ============================================================

    # Settings that need the microphone and connection restarted when they change.
    RESTART_KEYS = (
        "engine", "provider", "model", "base_url", "realtime_url", "realtime_model", "speech_to_text",
        "whisper_model", "listen_mode", "pause_seconds", "voice", "voice_engine", "profile",
    )

    def apply_settings(self, data: dict):
        was_running = bool(self.recorder and self.recorder.running)
        old_folder = self.settings.documents_folder
        before = {k: getattr(self.settings, k, None) for k in self.RESTART_KEYS}
        self.settings.update(data)
        self.settings.save()
        changed = any(getattr(self.settings, k, None) != v for k, v in before.items())
        if was_running and changed:
            self.stop()
            self.start()
        if self.settings.documents_folder != old_folder:
            self.open_library()

    def check_connection(self) -> str:
        try:
            return make_chat_client(self.settings, self.keys).check()
        except ChatError as e:
            return str(e)
