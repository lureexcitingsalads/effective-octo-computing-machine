"""Retrieval-augmented answering: find sources, then let the local model answer from them."""

from __future__ import annotations

import re
from typing import Iterator

from .store import Hit

SYSTEM_PROMPT = """You are an offline reference assistant. Answer using the numbered SOURCES provided.
- Cite sources inline like [1] or [2][3] for every factual claim.
- If the sources don't contain the answer, say so plainly, then you may add general knowledge clearly labelled "(not from sources)".
- For mechanical or safety-critical procedures, include warnings the sources give and never invent torque values, pressures, clearances or part numbers.
- Be concise and practical. Use steps or bullet points when it helps."""


def format_sources(hits: list[Hit], max_words: int = 300) -> str:
    blocks = []
    for i, h in enumerate(hits, 1):
        where = h.title + (f" > {h.section}" if h.section else "")
        words = h.body.split()
        body = " ".join(words[:max_words]) + (" ..." if len(words) > max_words else "")
        blocks.append(f"[{i}] ({h.pack}) {where}\n{body}")
    return "\n\n".join(blocks)


def build_messages(question: str, hits: list[Hit], history: list[dict] | None = None) -> list[dict]:
    user = (
        f"SOURCES:\n\n{format_sources(hits)}\n\nQUESTION: {question}"
        if hits
        else f"(No matching sources were found in the installed packs.)\n\nQUESTION: {question}"
    )
    return [{"role": "system", "content": SYSTEM_PROMPT}, *(history or []), {"role": "user", "content": user}]


_THINK = re.compile(r"<think>.*?</think>\s*", re.S)


def strip_thinking(stream: Iterator[str]) -> Iterator[str]:
    """Hide <think>...</think> blocks that reasoning models (Qwen3, DeepSeek-R1) emit."""
    buf = ""
    thinking = False
    for piece in stream:
        buf += piece
        while True:
            if thinking:
                end = buf.find("</think>")
                if end == -1:
                    buf = buf[-8:]
                    break
                buf = buf[end + 8:].lstrip()
                thinking = False
            else:
                start = buf.find("<think>")
                if start == -1:
                    # hold back a possible partial "<think" tag
                    safe = len(buf) - 7
                    if safe > 0:
                        yield buf[:safe]
                        buf = buf[safe:]
                    break
                if start:
                    yield buf[:start]
                buf = buf[start + 7:]
                thinking = True
    if buf and not thinking:
        yield buf
