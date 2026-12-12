"""Speech-to-text and text-to-speech engines.

Speech-to-text
- LocalWhisper: faster-whisper on this computer. The model downloads once on
  first use; after that it works with the network unplugged.
- OpenAITranscriber: OpenAI's transcription endpoint (cloud).

Text-to-speech
- WindowsVoice: the voices built into Windows (System.Speech). Local, no download.
- KokoroVoice: optional local voice (kokoro-onnx). Not installed by default;
  see the README for how to add it and for its licences.
"""

from __future__ import annotations

import io
import re
import threading
import wave
from pathlib import Path

import numpy as np

from .audio import resample, to_int16

# ============================================================
# Speech-to-text
# ============================================================


class LocalWhisper:
    def __init__(self, model_size: str, cache_dir: Path):
        self.model_size = model_size or "base.en"
        self.cache_dir = cache_dir
        self._model = None
        self._lock = threading.Lock()
        self.device = ""

    def load(self):
        with self._lock:
            if self._model is not None:
                return
            from faster_whisper import WhisperModel

            self.cache_dir.mkdir(parents=True, exist_ok=True)
            # A GPU is used when CUDA libraries are present; otherwise the CPU with int8 weights.
            try:
                self._model = WhisperModel(
                    self.model_size, device="cuda", compute_type="float16", download_root=str(self.cache_dir)
                )
                # Force a tiny run so a missing CUDA library fails here rather than mid-class.
                list(self._model.transcribe(np.zeros(16000, np.float32), language="en")[0])
                self.device = "GPU"
            except Exception:
                self._model = WhisperModel(
                    self.model_size, device="cpu", compute_type="int8", download_root=str(self.cache_dir)
                )
                self.device = "CPU"

    def transcribe(self, audio16k: np.ndarray) -> str:
        self.load()
        segments, _info = self._model.transcribe(
            audio16k.astype(np.float32),
            language="en",
            beam_size=1,
            vad_filter=True,  # Silero voice-activity filter drops room noise
            condition_on_previous_text=False,
        )
        return " ".join(s.text.strip() for s in segments).strip()


class OpenAITranscriber:
    MODEL = "gpt-transcribe"

    def __init__(self, api_key: str, model: str = ""):
        from openai import OpenAI

        self.client = OpenAI(api_key=api_key, timeout=30, max_retries=1)
        self.model = model or self.MODEL

    def transcribe(self, audio16k: np.ndarray) -> str:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(to_int16(audio16k).tobytes())
        buf.seek(0)
        buf.name = "question.wav"
        result = self.client.audio.transcriptions.create(model=self.model, file=buf, language="en")
        return (getattr(result, "text", "") or "").strip()


# ============================================================
# Text-to-speech
# ============================================================


def clean_for_speech(text: str) -> str:
    """Remove citations and markdown so the voice reads only the answer."""
    text = re.sub(r"\[(?:\d+(?:,\s*)?)+\]", "", text)
    text = re.sub(r"\((?:Source|Sources):[^)]*\)", "", text, flags=re.I)
    text = re.sub(r"[*_#`>]+", "", text)
    text = re.sub(r"^Sources?:.*$", "", text, flags=re.I | re.M)
    text = re.sub(r"\s+", " ", text)
    return re.sub(r"\s+([.,;:!?])", r"\1", text).strip()


class WindowsVoice:
    """Windows built-in speech through .NET System.Speech (via pythonnet)."""

    ASSEMBLY = "System.Speech, Version=3.0.0.0, Culture=neutral, PublicKeyToken=31bf3856ad364e35"

    def __init__(self, voice: str = ""):
        self.voice = voice

    @classmethod
    def _synth(cls):
        import clr  # pythonnet, installed with pywebview

        clr.AddReference(cls.ASSEMBLY)
        from System.Speech.Synthesis import SpeechSynthesizer

        return SpeechSynthesizer()

    @classmethod
    def voices(cls) -> list[str]:
        try:
            s = cls._synth()
            return [v.VoiceInfo.Name for v in s.GetInstalledVoices() if v.Enabled]
        except Exception:
            return []

    def synthesize(self, text: str) -> tuple[np.ndarray, int]:
        s = self._synth()
        from System.IO import MemoryStream  # available once _synth() has loaded .NET

        if self.voice:
            try:
                s.SelectVoice(self.voice)
            except Exception:
                pass  # unknown voice name: keep the system default
        ms = MemoryStream()
        s.SetOutputToWaveStream(ms)
        s.Speak(text)
        data = bytes(ms.ToArray())
        s.Dispose()
        with wave.open(io.BytesIO(data)) as w:
            rate = w.getframerate()
            pcm = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
        return pcm.astype(np.float32) / 32768.0, rate


class KokoroVoice:
    """Optional. Needs `pip install kokoro-onnx` and the two model files in the models folder."""

    MODEL_FILE = "kokoro-v1.0.onnx"
    VOICES_FILE = "voices-v1.0.bin"

    def __init__(self, models_dir: Path, voice: str = ""):
        self.models_dir = models_dir
        self.voice = voice or "af_heart"
        self._k = None

    def missing(self) -> str:
        try:
            import kokoro_onnx  # noqa: F401
        except Exception:
            return "The kokoro-onnx package is not installed."
        for f in (self.MODEL_FILE, self.VOICES_FILE):
            if not (self.models_dir / f).exists():
                return f"Kokoro file not found: {self.models_dir / f}"
        return ""

    def synthesize(self, text: str) -> tuple[np.ndarray, int]:
        if self._k is None:
            from kokoro_onnx import Kokoro

            self._k = Kokoro(str(self.models_dir / self.MODEL_FILE), str(self.models_dir / self.VOICES_FILE))
        samples, rate = self._k.create(text, voice=self.voice, speed=1.0, lang="en-us")
        return np.asarray(samples, dtype=np.float32), rate


def split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [p for p in parts if p]


def speak_text(engine, text: str, player, should_stop=lambda: False) -> None:
    """Synthesize sentence by sentence so speech starts after the first sentence is ready."""
    for sentence in split_sentences(clean_for_speech(text)):
        if should_stop():
            return
        audio, rate = engine.synthesize(sentence)
        if rate not in (16000, 22050, 24000, 44100, 48000):
            audio, rate = resample(audio, rate, 24000), 24000
        player.play(audio, rate)
