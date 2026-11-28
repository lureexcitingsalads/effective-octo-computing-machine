"""Split documents into retrieval-sized chunks.

Chunks are ~200-350 words and never cross a section boundary, so every hit
can be labelled "Title > Section" and stays on one topic.
"""

from __future__ import annotations

import re

TARGET_WORDS = 220
MAX_WORDS = 350

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")


def _split_long(paragraph: str, max_words: int) -> list[str]:
    """Break an over-long paragraph on sentence boundaries (hard-wrap as last resort)."""
    out: list[str] = []
    cur: list[str] = []
    n = 0
    for sent in _SENTENCE_SPLIT.split(paragraph):
        words = sent.split()
        while len(words) > max_words:  # a single monster "sentence" (lists, tables)
            if cur:
                out.append(" ".join(cur))
                cur, n = [], 0
            out.append(" ".join(words[:max_words]))
            words = words[max_words:]
        if n + len(words) > max_words and cur:
            out.append(" ".join(cur))
            cur, n = [], 0
        cur.extend(words)
        n += len(words)
    if cur:
        out.append(" ".join(cur))
    return out


def chunk_text(text: str, target: int = TARGET_WORDS, max_words: int = MAX_WORDS) -> list[str]:
    """Group paragraphs into chunks of roughly ``target`` words."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    pieces: list[str] = []
    for p in paragraphs:
        p = re.sub(r"[ \t]*\n[ \t]*", " ", p)
        if len(p.split()) > max_words:
            pieces.extend(_split_long(p, max_words))
        else:
            pieces.append(p)

    chunks: list[str] = []
    cur: list[str] = []
    n = 0
    for piece in pieces:
        w = len(piece.split())
        if cur and n + w > max_words:
            chunks.append("\n\n".join(cur))
            cur, n = [], 0
        cur.append(piece)
        n += w
        if n >= target:
            chunks.append("\n\n".join(cur))
            cur, n = [], 0
    if cur:
        # Fold a tiny tail into the previous chunk rather than leaving a scrap.
        tail = "\n\n".join(cur)
        if chunks and n < target // 4 and len(chunks[-1].split()) + n <= max_words:
            chunks[-1] += "\n\n" + tail
        else:
            chunks.append(tail)
    return chunks


def chunk_sections(
    sections: list[tuple[str, str]], target: int = TARGET_WORDS, max_words: int = MAX_WORDS
) -> list[tuple[str, str]]:
    """[(section_heading, text), ...] -> [(section_heading, chunk_text), ...]"""
    out: list[tuple[str, str]] = []
    for heading, text in sections:
        for c in chunk_text(text, target, max_words):
            if len(c.split()) >= 8:  # drop stubs like a lone caption
                out.append((heading, c))
    return out
