"""Builds the request that turns a question plus document passages into an answer."""

from __future__ import annotations

from .library import Passage

NOT_FOUND = "I could not find this in your documents."

CLASSROOM_ROLE = """
Your situation:
- You are in a classroom during a lesson. The instructor is teaching students, and you are listening.
- Anything said before a question is the instructor talking to the class. It is not addressed to you. Never respond to it, comment on it, or thank or praise anyone for it.
- You speak only when the instructor calls you by name. Then answer the question for the students in the room: give the answer and stop.
- Do not address the instructor personally, compliment the question, comment on how the instructor is teaching, or add greetings or closing remarks.
- Use what was said earlier only to work out what the question refers to.
- If the documents show which platform the class uses (for example a Siemens TIA Portal study guide), assume that platform and do not ask.
""".strip()

DOCUMENT_RULES = f"""
Answering from the instructor's documents:
- Use only the numbered passages below. Do not add facts from general knowledge.
- After each claim, cite its passage number in square brackets, for example [1].
- If the passages do not answer the question, reply exactly: "{NOT_FOUND}" and nothing else.
- If passages disagree, say so and cite both.
- Keep the answer short enough to read aloud in under 30 seconds.
- Write plain text with no Markdown formatting.
""".strip()

GENERAL_RULES = """
No document folder is connected, so answer from general knowledge.
Keep the answer short enough to read aloud in under 30 seconds. If you are unsure, say so.
Write plain text with no Markdown formatting.
""".strip()


def format_passages(passages: list[Passage]) -> str:
    blocks = []
    for i, p in enumerate(passages, start=1):
        head = f"[{i}] {p.label()} (file modified {p.modified})"
        if p.title:
            head += f", title: {p.title}"
        blocks.append(f"{head}\n{p.text}")
    return "\n\n".join(blocks)


def name_variants(name_field: str) -> list[str]:
    """The assistant's name plus any other spellings, separated by commas."""
    return [n.strip() for n in (name_field or "").split(",") if n.strip()]


def addressed_question(text: str, name_field: str) -> str | None:
    """If the speech calls the assistant by name, return it with the name removed; otherwise None.

    "Saya, what is a PROFINET device name?" -> "what is a PROFINET device name?"
    """
    import re

    for name in sorted(name_variants(name_field), key=len, reverse=True):
        pattern = re.compile(r"(?:\b(?:hey|okay|ok|hi)\s+)?\b" + re.escape(name) + r"\b[\s,.:;!?-]*", re.IGNORECASE)
        if pattern.search(text):
            rest = pattern.sub(" ", text, count=1).strip(" ,.;:-")
            return rest or text.strip()
    return None


CONTEXT_INTRO = (
    "What the instructor said to the students just before the question. It was not said to you. "
    "It comes from speech recognition and may contain errors; use it only to understand what the question refers to:"
)


def build_request(
    profile: str, question: str, passages: list[Passage], use_documents: bool, context: str = ""
) -> tuple[str, list[dict]]:
    """Return (system prompt, messages)."""
    if use_documents:
        system = f"{profile.strip()}\n\n{CLASSROOM_ROLE}\n\n{DOCUMENT_RULES}"
        if passages:
            content = f"Passages:\n\n{format_passages(passages)}\n\nQuestion: {question}"
        else:
            content = f"Passages: none matched this question.\n\nQuestion: {question}"
    else:
        system = f"{profile.strip()}\n\n{CLASSROOM_ROLE}\n\n{GENERAL_RULES}"
        content = question
    if context:
        content = f"{CONTEXT_INTRO}\n{context}\n\n{content}"
    return system, [{"role": "user", "content": content}]


def is_not_found(answer: str) -> bool:
    return answer.strip().lower().startswith(NOT_FOUND.lower().rstrip("."))
