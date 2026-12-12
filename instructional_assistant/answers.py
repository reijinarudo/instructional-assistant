"""Builds the request that turns a question plus document passages into an answer."""

from __future__ import annotations

from .library import Passage

NOT_FOUND = "I could not find this in your documents."

DOCUMENT_RULES = f"""
Answering from the instructor's documents:
- Use only the numbered passages below. Do not add facts from general knowledge.
- After each claim, cite its passage number in square brackets, for example [1].
- If the passages do not answer the question, reply exactly: "{NOT_FOUND}" Then, in one sentence, name what you would need.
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


def build_request(profile: str, question: str, passages: list[Passage], use_documents: bool) -> tuple[str, list[dict]]:
    """Return (system prompt, messages)."""
    if use_documents:
        system = f"{profile.strip()}\n\n{DOCUMENT_RULES}"
        if passages:
            content = f"Passages:\n\n{format_passages(passages)}\n\nQuestion: {question}"
        else:
            content = f"Passages: none matched this question.\n\nQuestion: {question}"
    else:
        system = f"{profile.strip()}\n\n{GENERAL_RULES}"
        content = question
    return system, [{"role": "user", "content": content}]


def is_not_found(answer: str) -> bool:
    return answer.strip().lower().startswith(NOT_FOUND.lower().rstrip("."))
