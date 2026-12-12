"""Microphone capture and playback with sounddevice.

The recorder supports two listening modes:
- push to talk: audio is kept only while the button or key is held;
- open listening: an utterance ends after a pause of `pause_seconds`.

Both report a 0..1 sound level so the window can animate the orb.
"""

from __future__ import annotations

import collections
import queue
import threading
import time
from typing import Callable

import numpy as np
import sounddevice as sd


def level_of(block: np.ndarray) -> float:
    """Rough loudness 0..1 of a float32 block."""
    if block.size == 0:
        return 0.0
    rms = float(np.sqrt(np.mean(np.square(block, dtype=np.float64))))
    return min(1.0, rms * 8.0)


def to_int16(audio: np.ndarray) -> np.ndarray:
    return (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16)


def resample(audio: np.ndarray, src: int, dst: int) -> np.ndarray:
    if src == dst or audio.size == 0:
        return audio
    n = int(round(audio.size * dst / src))
    x_old = np.linspace(0.0, 1.0, audio.size, endpoint=False)
    x_new = np.linspace(0.0, 1.0, n, endpoint=False)
    return np.interp(x_new, x_old, audio).astype(np.float32)


class Recorder:
    """Captures mono float32 audio at `rate`."""

    def __init__(
        self,
        rate: int = 16000,
        on_level: Callable[[float], None] | None = None,
        on_utterance: Callable[[np.ndarray], None] | None = None,
        on_block: Callable[[np.ndarray], None] | None = None,
    ):
        self.rate = rate
        self.on_level = on_level or (lambda _x: None)
        self.on_utterance = on_utterance or (lambda _a: None)
        self.on_block = on_block  # realtime mode: every block goes straight to the server
        self.mode = "push_to_talk"
        self.pause_seconds = 1.6
        self.min_speech_seconds = 0.5
        self.max_seconds = 20.0  # open listening: long stretches of talk are taken in pieces
        self.paused = False  # set while the assistant speaks so it does not hear itself
        self._stream = None
        self._q: queue.Queue = queue.Queue()
        self._thread = None
        self._running = False
        self._ptt = False
        self._ptt_buf: list[np.ndarray] = []
        self._lock = threading.Lock()

    # ---------- control ----------

    def start(self):
        if self._running:
            return
        self._running = True
        self._stream = sd.InputStream(
            samplerate=self.rate, channels=1, dtype="float32", blocksize=int(self.rate * 0.03), callback=self._cb
        )
        self._stream.start()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
        self.on_level(0.0)

    @property
    def running(self) -> bool:
        return self._running

    def press(self):
        with self._lock:
            self._ptt_buf = []
            self._ptt = True

    def release(self) -> np.ndarray:
        with self._lock:
            self._ptt = False
            audio = np.concatenate(self._ptt_buf) if self._ptt_buf else np.zeros(0, np.float32)
            self._ptt_buf = []
        return audio

    # ---------- internals ----------

    def _cb(self, indata, frames, time_info, status):
        self._q.put(indata[:, 0].copy())

    def _loop(self):
        # Room noise is estimated from the quietest moments of the last 10 seconds, so the
        # gate keeps working when a fan, projector, or open window raises the background level.
        recent: collections.deque = collections.deque(maxlen=int(10 / 0.03))
        speech: list[np.ndarray] = []
        speaking = False
        silent_for = 0.0
        spoken = 0.0
        while self._running:
            try:
                block = self._q.get(timeout=0.2)
            except queue.Empty:
                continue
            dur = block.size / self.rate
            lvl = level_of(block)

            if self.paused:
                self.on_level(0.0)
                speech, speaking, silent_for, spoken = [], False, 0.0, 0.0
                continue

            if self.on_block is not None:  # realtime engine
                if self.mode == "open" or self._ptt:
                    self.on_level(lvl)
                    self.on_block(block)
                else:
                    self.on_level(0.0)
                continue

            if self.mode == "push_to_talk":
                with self._lock:
                    if self._ptt:
                        self._ptt_buf.append(block)
                self.on_level(lvl if self._ptt else 0.0)
                continue

            # Open listening: energy gate with an adaptive noise floor and hysteresis.
            self.on_level(lvl)
            rms = float(np.sqrt(np.mean(block.astype(np.float64) ** 2)))
            recent.append(rms)
            if len(recent) < 20:
                continue  # learn the room for the first half second
            noise = float(np.percentile(recent, 10))
            start_level = max(0.006, noise * 3.0)
            quiet_level = max(0.004, noise * 1.8)
            loud = rms > (quiet_level if speaking else start_level)
            if loud:
                if not speaking:
                    speaking = True
                    speech = []
                    spoken = 0.0
                speech.append(block)
                spoken += dur
                silent_for = 0.0
            else:
                if not speaking:
                    continue
                speech.append(block)
                silent_for += dur
            total = sum(b.size for b in speech) / self.rate
            if speaking and (silent_for >= self.pause_seconds or total >= self.max_seconds):
                if spoken >= self.min_speech_seconds:
                    self.on_utterance(np.concatenate(speech))
                speech, speaking, silent_for, spoken = [], False, 0.0, 0.0


class Player:
    """Plays mono audio and reports its level while playing."""

    def __init__(self, on_level: Callable[[float], None] | None = None):
        self.on_level = on_level or (lambda _x: None)
        self._stop = threading.Event()
        self._done = threading.Event()
        self._done.set()

    @property
    def playing(self) -> bool:
        return not self._done.is_set()

    def stop(self):
        self._stop.set()

    def play(self, audio: np.ndarray, rate: int, block_seconds: float = 0.05) -> None:
        """Blocking playback of float32 audio in -1..1."""
        self._stop.clear()
        self._done.clear()
        try:
            audio = np.asarray(audio, dtype=np.float32)
            step = max(1, int(rate * block_seconds))
            with sd.OutputStream(samplerate=rate, channels=1, dtype="float32") as out:
                for i in range(0, audio.size, step):
                    if self._stop.is_set():
                        break
                    block = audio[i : i + step]
                    self.on_level(level_of(block))
                    out.write(block.reshape(-1, 1))
        finally:
            self.on_level(0.0)
            self._done.set()


class StreamPlayer:
    """Plays audio that arrives in pieces (realtime engine). Feed int16 bytes with add()."""

    def __init__(self, rate: int, on_level: Callable[[float], None] | None = None):
        self.rate = rate
        self.on_level = on_level or (lambda _x: None)
        self._buf = bytearray()
        self._lock = threading.Lock()
        self._stream = None
        self._last_audio = 0.0

    def start(self):
        self._stream = sd.OutputStream(
            samplerate=self.rate, channels=1, dtype="int16", blocksize=int(self.rate * 0.04), callback=self._cb
        )
        self._stream.start()

    def stop(self):
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
        self.clear()

    def add(self, pcm16: bytes):
        with self._lock:
            self._buf.extend(pcm16)
            self._last_audio = time.monotonic()

    def clear(self):
        with self._lock:
            self._buf.clear()

    @property
    def busy(self) -> bool:
        with self._lock:
            return len(self._buf) > 0

    def _cb(self, outdata, frames, time_info, status):
        need = frames * 2
        with self._lock:
            chunk = bytes(self._buf[:need])
            del self._buf[:need]
        if len(chunk) < need:
            chunk += b"\x00" * (need - len(chunk))
        arr = np.frombuffer(chunk, dtype=np.int16)
        outdata[:, 0] = arr
        self.on_level(level_of(arr.astype(np.float32) / 32768.0))
