"""Language model providers.

Each provider is described once in PROVIDERS. OpenAI, Gemini, any other
OpenAI-compatible cloud service, and local servers (llama-server, Ollama,
LM Studio) all use the openai package with a different base URL. Anthropic
uses its own package.

Model names change often. The defaults below were checked against each
provider's model list on 2026-12-11; the Model box in Settings overrides them.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterator


@dataclass(frozen=True)
class Provider:
    id: str
    label: str
    base_url: str  # blank = the SDK default
    default_model: str
    key_env: str  # environment variable that may hold the key
    key_url: str  # where to get a key
    needs_key: bool = True
    is_local: bool = False
    editable_url: bool = False
    cloud_speech: bool = False  # offers speech-to-text and a realtime voice engine
    where: str = ""  # plain-language destination, shown in the privacy summary


PROVIDERS: dict[str, Provider] = {
    "openai": Provider(
        id="openai",
        label="OpenAI (ChatGPT)",
        base_url="",
        default_model="gpt-5.4-mini",
        key_env="OPENAI_API_KEY",
        key_url="https://platform.openai.com/api-keys",
        cloud_speech=True,
        where="OpenAI",
    ),
    "gemini": Provider(
        id="gemini",
        label="Google Gemini",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        default_model="gemini-3.5-flash-lite",
        key_env="GEMINI_API_KEY",
        key_url="https://aistudio.google.com/apikey",
        where="Google",
    ),
    "anthropic": Provider(
        id="anthropic",
        label="Anthropic Claude",
        base_url="",
        default_model="claude-haiku-5-5",
        key_env="ANTHROPIC_API_KEY",
        key_url="https://platform.claude.com/settings/keys",
        where="Anthropic",
    ),
    "custom": Provider(
        id="custom",
        label="Other cloud service (OpenAI-compatible)",
        base_url="",
        default_model="",
        key_env="CUSTOM_API_KEY",
        key_url="",
        editable_url=True,
        where="the service at the address you entered",
    ),
    "local": Provider(
        id="local",
        label="Local model (this computer or your network)",
        base_url="http://localhost:8080/v1",
        default_model="local",
        key_env="",
        key_url="",
        needs_key=False,
        is_local=True,
        editable_url=True,
        where="the local server",
    ),
}

# Common local servers and the address each one uses by default.
LOCAL_SERVER_EXAMPLES = {
    "llama.cpp llama-server": "http://localhost:8080/v1",
    "Ollama": "http://localhost:11434/v1",
    "LM Studio": "http://localhost:1234/v1",
}


def get_provider(provider_id: str) -> Provider:
    return PROVIDERS.get(provider_id, PROVIDERS["openai"])


def is_loopback(url: str) -> bool:
    from urllib.parse import urlparse

    host = (urlparse(url).hostname or "").lower()
    return host in ("localhost", "127.0.0.1", "::1")


# ============================================================
# Chat clients
# ============================================================


class ChatError(Exception):
    pass


class ChatClient:
    """Streams a reply from the chosen provider. stream() yields text pieces."""

    def __init__(self, provider: Provider, api_key: str, model: str = "", base_url: str = "", timeout: float = 30.0):
        self.provider = provider
        self.model = model or provider.default_model
        self.base_url = base_url or provider.base_url
        self.api_key = api_key
        self.timeout = timeout
        if provider.needs_key and not api_key:
            raise ChatError(f"No API key set for {provider.label}. Open Settings and paste your key.")
        if provider.editable_url and not self.base_url:
            raise ChatError("Enter the server address in Settings.")
        if not self.model:
            raise ChatError("Enter a model name in Settings.")
        self._client = None

    def _openai(self):
        if self._client is None:
            from openai import OpenAI

            self._client = OpenAI(
                api_key=self.api_key or "not-needed",
                base_url=self.base_url or None,
                timeout=self.timeout,
                max_retries=1,
            )
        return self._client

    def _anthropic(self):
        if self._client is None:
            import anthropic

            self._client = anthropic.Anthropic(api_key=self.api_key, timeout=self.timeout, max_retries=1)
        return self._client

    def stream(self, system: str, messages: list[dict], max_tokens: int = 400) -> Iterator[str]:
        try:
            if self.provider.id == "anthropic":
                yield from self._stream_anthropic(system, messages, max_tokens)
            else:
                yield from self._stream_openai(system, messages, max_tokens)
        except ChatError:
            raise
        except Exception as e:
            raise ChatError(friendly_error(e, self.provider)) from e

    def _stream_openai(self, system, messages, max_tokens) -> Iterator[str]:
        client = self._openai()
        kwargs = dict(
            model=self.model,
            messages=[{"role": "system", "content": system}, *messages],
            stream=True,
        )
        # Newer OpenAI models take max_completion_tokens; other servers take max_tokens.
        if self.provider.id == "openai":
            kwargs["max_completion_tokens"] = max_tokens * 4  # room for reasoning tokens
            kwargs["reasoning_effort"] = "none"  # start speaking sooner; retried without it if unsupported
        else:
            kwargs["max_tokens"] = max_tokens
        try:
            response = client.chat.completions.create(**kwargs)
        except Exception as e:
            if "reasoning_effort" not in str(e) or "reasoning_effort" not in kwargs:
                raise
            kwargs.pop("reasoning_effort")
            response = client.chat.completions.create(**kwargs)
        for chunk in response:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            text = getattr(delta, "content", None)
            if text:
                yield text

    def _stream_anthropic(self, system, messages, max_tokens) -> Iterator[str]:
        client = self._anthropic()
        with client.messages.stream(
            model=self.model, system=system, messages=messages, max_tokens=max_tokens
        ) as stream:
            for text in stream.text_stream:
                yield text

    def check(self) -> str:
        """Send a one-word test request. Returns "" on success or an error message."""
        try:
            reply = "".join(self.stream("Reply with the word ready.", [{"role": "user", "content": "Test"}], 16))
            return "" if reply.strip() else "The service answered with an empty reply."
        except ChatError as e:
            return str(e)


def friendly_error(e: Exception, provider: Provider) -> str:
    text = str(e)
    name = type(e).__name__
    low = text.lower()
    if "401" in text or "authentication" in low or "invalid api key" in low or "incorrect api key" in low:
        return f"{provider.label} did not accept the API key. Check it in Settings."
    if "404" in text and "model" in low:
        return "The service does not recognise that model name. Check the Model box in Settings."
    if "429" in text or "quota" in low or "rate limit" in low:
        return f"{provider.label} refused the request: usage limit or billing balance reached."
    if "connect" in low or "timed out" in low or "timeout" in low or name in ("APIConnectionError", "APITimeoutError"):
        where = "the local server" if provider.is_local else provider.label
        return f"Could not reach {where}. Check the network connection and the server address."
    return f"{provider.label} returned an error: {text[:200]}"


def make_chat_client(settings, keys) -> ChatClient:
    provider = get_provider(settings.provider)
    key = keys.get(provider.id, provider.key_env)
    return ChatClient(provider, key, settings.model, settings.base_url)


# ============================================================
# Privacy summary
# ============================================================


def privacy_summary(settings) -> dict:
    """Plain-language description of where each kind of data goes with these settings."""
    provider = get_provider(settings.provider)
    lines = []
    cloud = []

    if settings.engine == "realtime":
        url = settings.realtime_url.strip()
        if not url:
            dest = "OpenAI"
        elif is_loopback(url):
            dest = "this computer"
        else:
            dest = "the speech server at " + url
        if url or settings.listen_mode == "open":
            # Speech is transcribed here; only text is sent.
            lines.append(("Microphone audio", "this computer (speech-to-text runs locally)"))
            if settings.listen_mode == "open":
                lines.append(("Class speech", "stays on this computer unless the assistant's name is said; then the question and up to three minutes of recent speech, as text, go to " + dest))
            else:
                lines.append(("Your question", dest))
        else:
            lines.append(("Microphone audio", dest + " (while you hold the button)"))
        lines.append(("Answers and voice", dest))
        if settings.documents_folder:
            lines.append(("Documents", "searched on this computer; matching passages go to " + dest))
        if dest == "OpenAI":
            cloud.append("OpenAI")
    else:
        if settings.speech_to_text == "cloud" and provider.cloud_speech:
            lines.append(("Microphone audio", provider.where))
            cloud.append(provider.where)
        else:
            lines.append(("Microphone audio", "this computer (speech-to-text runs locally)"))

        if provider.is_local:
            url = settings.base_url or provider.base_url
            dest = "this computer" if is_loopback(url) else f"the local server at {url}"
        else:
            dest = provider.where
            cloud.append(provider.where)
        lines.append(("Your question", dest))
        if settings.documents_folder:
            lines.append(("Documents", f"indexed on this computer; the few matching passages go to {dest} with each question"))
        voice = {"windows": "this computer (Windows voice)", "kokoro": "this computer (Kokoro voice)"}.get(
            settings.voice_engine, "this computer"
        )
        lines.append(("Spoken answers", voice if settings.speak_answers else "off (text only)"))

    on_network = any("server at" in d for _, d in lines)
    if cloud:
        badge = "Cloud: sends data to " + ", ".join(sorted(set(cloud)))
    elif on_network:
        badge = "Local network: nothing goes to a cloud service"
    else:
        badge = "Local: nothing leaves this computer"
    return {"badge": badge, "cloud": bool(cloud), "lines": [{"what": a, "where": b} for a, b in lines]}
