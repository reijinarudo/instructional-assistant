"""Realtime speech-to-speech engine.

Talks the OpenAI Realtime WebSocket protocol (GA event names).

With OpenAI, microphone audio streams to the service, and document search works
through a function tool: the model calls search_documents, this program
searches the folder on this computer, and the matching passages go back.

With a local speech server (for example the open-source Hugging Face
speech-to-speech package), this program transcribes the question on this
computer, always searches the documents itself, and sends the question with the
passages as text. The server answers with its model and speaks the reply in its
own voice. Small local models do not call the search tool reliably, so this
path does not depend on them choosing to.
"""

from __future__ import annotations

import asyncio
import base64
import json
import queue
import threading
from typing import Callable

import numpy as np

from . import answers
from .answers import DOCUMENT_RULES
from .audio import StreamPlayer, resample, to_int16
from .library import describe_sources

RATE = 24000
OPENAI_URL = "wss://api.openai.com/v1/realtime"
DEFAULT_MODEL = "gpt-realtime-2.1"

SEARCH_TOOL = {
    "type": "function",
    "name": "search_documents",
    "description": "Search the instructor's course documents (manuals, procedures, course materials). "
    "Call this before answering any question the documents could cover.",
    "parameters": {
        "type": "object",
        "properties": {"query": {"type": "string", "description": "What to look for, in a few words."}},
        "required": ["query"],
    },
}


def build_url(realtime_url: str, model: str) -> tuple[str, bool]:
    """Return (websocket URL, is_openai)."""
    url = realtime_url.strip().rstrip("/")
    if not url:
        return f"{OPENAI_URL}?model={model or DEFAULT_MODEL}", True
    if url.startswith("http://"):
        url = "ws://" + url[len("http://") :]
    elif url.startswith("https://"):
        url = "wss://" + url[len("https://") :]
    if not url.endswith("/realtime"):
        url += "/realtime"
    return url, False


def session_config(
    instructions: str,
    voice: str,
    open_listening: bool,
    pause_seconds: float,
    speak: bool,
    with_tools: bool,
    server_vad: bool | None = None,
) -> dict:
    """server_vad: None = on only for open listening. True forces it on (servers without manual commit)."""
    use_vad = open_listening if server_vad is None else server_vad
    session: dict = {
        "type": "realtime",
        "instructions": instructions,
        "audio": {
            "input": {
                "format": {"type": "audio/pcm", "rate": RATE},
                "turn_detection": (
                    {
                        "type": "server_vad",
                        "create_response": True,
                        "interrupt_response": False,
                        "silence_duration_ms": int((pause_seconds if open_listening else 0.6) * 1000),
                    }
                    if use_vad
                    else None
                ),
            },
            "output": {"format": {"type": "audio/pcm", "rate": RATE}},
        },
        "output_modalities": ["audio"] if speak else ["text"],
    }
    if voice:
        session["audio"]["output"]["voice"] = voice
    if with_tools:
        session["tools"] = [SEARCH_TOOL]
        session["tool_choice"] = "auto"
    return session


class RealtimeEngine:
    def __init__(
        self,
        settings,
        api_key: str,
        profile: str,
        library,
        on_event: Callable[[str, dict], None],
        on_level: Callable[[float], None],
    ):
        self.settings = settings
        self.api_key = api_key
        self.profile = profile
        self.library = library
        self.emit = on_event
        self.on_level = on_level
        self._out: queue.Queue = queue.Queue()
        self._thread = None
        self._running = False
        self._loop = None
        self.player = StreamPlayer(RATE, on_level=self._player_level)
        self.speaking = False
        self.is_openai = not settings.realtime_url.strip()
        self._pending_sources: list[dict] = []

    def _player_level(self, lvl: float):
        if self.speaking:
            self.on_level(lvl)

    # ---------- called from the UI / recorder threads ----------

    def start(self):
        self._running = True
        self._thread = threading.Thread(target=lambda: asyncio.run(self._run()), daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        self.player.stop()

    def send_audio(self, block16k: np.ndarray):
        """Recorder blocks arrive at 16 kHz float32; the protocol wants 24 kHz PCM16."""
        if self.speaking:
            return  # do not let the assistant hear itself
        pcm = to_int16(resample(block16k, 16000, RATE)).tobytes()
        self._out.put({"type": "input_audio_buffer.append", "audio": base64.b64encode(pcm).decode("ascii")})

    def finish_turn(self):
        """Push to talk released (OpenAI audio path): ask for an answer to what was just said."""
        self._out.put({"type": "input_audio_buffer.commit"})
        self._out.put({"type": "response.create"})

    @property
    def text_turns(self) -> bool:
        """Questions go as text (transcribed and searched on this computer) for local speech
        servers, and for open listening, where only speech that names the assistant is sent.
        OpenAI push to talk streams audio."""
        return not self.is_openai or self.settings.listen_mode == "open"

    def ask(self, question: str, context: str = "") -> None:
        """Send a question as text, with document passages found on this computer."""
        use_docs = bool(self.library and self.library.status.passages)
        passages = self.library.search(question) if use_docs else []
        if use_docs and not passages and context:
            passages = self.library.search(context[-300:] + " " + question)
        self._pending_sources = describe_sources(passages)
        self.emit("question", {"text": question})
        if use_docs and self.settings.documents_only and not passages:
            if self.is_openai:
                # Say it in the same voice as every other answer.
                self._pending_sources = []
                self.emit("state", {"state": "thinking"})
                self._out.put(
                    {
                        "type": "response.create",
                        "response": {"instructions": f'Say exactly this and nothing else: "{answers.NOT_FOUND}"'},
                    }
                )
                return
            self.emit("answer_done", {"text": answers.NOT_FOUND, "sources": [], "not_found": True})
            self.emit("state", {"state": "listening"})
            return
        system, messages = answers.build_request("", question, passages, use_docs, context)
        # The rules travel with each question, so they apply even if the folder finished
        # indexing after the session started.
        text = system.strip() + "\n\n" + messages[0]["content"] if use_docs else messages[0]["content"]
        self.emit("state", {"state": "thinking"})
        self._out.put(
            {
                "type": "conversation.item.create",
                "item": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": text}]},
            }
        )
        self._out.put({"type": "response.create"})

    # ---------- session ----------

    async def _run(self):
        import websockets

        s = self.settings
        url, is_openai = build_url(s.realtime_url, s.realtime_model)
        headers = {"Authorization": f"Bearer {self.api_key}"} if is_openai else {}
        has_docs = bool(self.library and self.library.status.passages)
        with_tools = has_docs and not self.text_turns
        instructions = self.profile.strip() + "\n\n" + answers.CLASSROOM_ROLE
        if with_tools:
            instructions += (
                "\n\n" + DOCUMENT_RULES.replace("below", "returned by search_documents")
                + "\n- Always call search_documents before answering a course question. Call it first, without saying anything beforehand."
                + "\n- When speaking, name the document instead of reading passage numbers."
            )
        elif has_docs:
            instructions += (
                "\n\n" + DOCUMENT_RULES.replace("below", "in the user's message")
                + "\n- When speaking, name the document instead of reading passage numbers."
            )
        voice = s.voice or ("marin" if is_openai else "")  # a local server keeps its own default voice
        try:
            async with websockets.connect(
                url, additional_headers=headers, max_size=None, ping_interval=20, ping_timeout=60, close_timeout=5
            ) as ws:
                await ws.send(
                    json.dumps(
                        {
                            "type": "session.update",
                            "session": session_config(
                                instructions,
                                voice,
                                s.listen_mode == "open" and not self.text_turns,
                                s.pause_seconds,
                                True,  # live voice conversation always answers aloud
                                with_tools,
                                server_vad=False if self.text_turns else None,
                            ),
                        }
                    )
                )
                self.player.start()
                self.emit("connected", {"where": "OpenAI" if is_openai else url})
                await asyncio.gather(self._sender(ws), self._receiver(ws))
        except Exception as e:
            self.emit("error", {"message": f"Realtime connection failed: {e}"})
        finally:
            self.player.stop()
            self.emit("disconnected", {})

    async def _sender(self, ws):
        while self._running:
            try:
                msg = self._out.get_nowait()
            except queue.Empty:
                await asyncio.sleep(0.01)
                if self.speaking and not self.player.busy:
                    self.speaking = False
                    self.emit("state", {"state": "listening"})
                continue
            await ws.send(json.dumps(msg))
        await ws.close()

    async def _receiver(self, ws):
        sources: list[dict] = []
        text = ""
        searching = False  # the current response is a document search, not the answer
        while self._running:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=0.5)
            except asyncio.TimeoutError:
                continue
            except Exception:
                return
            msg = json.loads(raw)
            typ = msg.get("type", "")

            if typ == "input_audio_buffer.speech_started":
                self.emit("state", {"state": "hearing"})
            elif typ in ("input_audio_buffer.speech_stopped", "input_audio_buffer.committed"):
                self.emit("state", {"state": "thinking"})
                text, sources = "", []
            elif typ == "response.created" and self.text_turns and not searching:
                text, sources = "", list(self._pending_sources)
            elif typ == "conversation.item.input_audio_transcription.completed":
                self.emit("question", {"text": msg.get("transcript", "")})
            elif typ in ("response.output_text.delta", "response.output_audio_transcript.delta"):
                text += msg.get("delta", "")
                self.emit("answer_delta", {"text": text})
            elif typ in ("response.output_text.done", "response.output_audio_transcript.done"):
                final = msg.get("text") or msg.get("transcript") or ""
                if final and not text:  # servers that send the text only at the end
                    text = final
                    self.emit("answer_delta", {"text": text})
            elif typ == "response.output_audio.delta":
                if not self.speaking:
                    self.speaking = True
                    self.emit("state", {"state": "speaking"})
                self.player.add(base64.b64decode(msg.get("delta", "")))
            elif typ == "response.function_call_arguments.done" and msg.get("name") == "search_documents":
                text = ""  # drop any words spoken before the search; the answer follows it
                searching = True
                try:
                    query = json.loads(msg.get("arguments") or "{}").get("query", "")
                except Exception:
                    query = ""
                passages = self.library.search(query) if (self.library and query) else []
                sources.extend(describe_sources(passages))
                output = {
                    "passages": [
                        {"number": i, "source": p.label(), "modified": p.modified, "text": p.text}
                        for i, p in enumerate(passages, start=1)
                    ]
                    or "No matching passages."
                }
                self._out.put(
                    {
                        "type": "conversation.item.create",
                        "item": {"type": "function_call_output", "call_id": msg.get("call_id"), "output": json.dumps(output)},
                    }
                )
                self._out.put({"type": "response.create"})
            elif typ == "response.done":
                status = (msg.get("response") or {}).get("status", "completed")
                outputs = (msg.get("response") or {}).get("output") or []
                called_tool = searching or any(o.get("type") == "function_call" for o in outputs)
                searching = False
                if not called_tool:
                    if status == "failed":
                        detail = ((msg.get("response") or {}).get("status_details") or {}).get("error") or {}
                        self.emit("error", {"message": detail.get("message", "The answer failed.")})
                    self.emit("answer_done", {"text": text, "sources": sources})
                    if not self.speaking:
                        self.emit("state", {"state": "listening"})
            elif typ == "error":
                err = msg.get("error") or {}
                self.emit("error", {"message": err.get("message", str(msg))})
