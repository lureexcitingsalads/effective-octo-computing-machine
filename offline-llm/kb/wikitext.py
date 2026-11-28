"""Turn MediaWiki markup into plain text, split by section.

Regex-based and dependency-free: good enough for retrieval, fast enough to
chew through all of English Wikipedia in a few hours on a laptop. It drops
templates (infoboxes, citation templates, navboxes), tables, references,
images and categories, and keeps prose, lists and headings.
"""

from __future__ import annotations

import html
import re

SKIP_SECTIONS = {
    "references", "external links", "see also", "further reading", "notes",
    "bibliography", "sources", "citations", "footnotes", "notes and references",
    "works cited", "general references", "explanatory notes",
}

_COMMENT = re.compile(r"<!--.*?-->", re.S)
_REF_PAIR = re.compile(r"<ref[^>/]*>.*?</ref\s*>", re.S | re.I)
_REF_SELF = re.compile(r"<ref[^>]*/>", re.I)
_DROP_TAGS = re.compile(
    r"<(gallery|math|chem|score|timeline|syntaxhighlight|source|imagemap|graph|mapframe)"
    r"[^>]*>.*?</\1\s*>",
    re.S | re.I,
)
_TEMPLATE = re.compile(r"\{\{[^{}]*\}\}")
_TABLE = re.compile(r"\{\|(?:(?!\{\|).)*?\|\}", re.S)
_FILE_LINK = re.compile(
    r"\[\[(?:File|Image|Media):[^\[\]]*(?:\[\[[^\[\]]*\]\][^\[\]]*)*\]\]", re.I
)
_CATEGORY = re.compile(r"\[\[Category:[^\]]*\]\]", re.I)
_INTERWIKI = re.compile(r"\[\[[a-z]{2,3}(?:-[a-z]+)?:[^\]]*\]\]")
_LINK_PIPED = re.compile(r"\[\[[^\[\]|]*\|([^\[\]]*)\]\]")
_LINK = re.compile(r"\[\[([^\[\]|]*)\]\]")
_EXT_LABEL = re.compile(r"\[(?:https?:)?//[^\s\]]+\s+([^\]]*)\]")
_EXT_BARE = re.compile(r"\[(?:https?:)?//[^\s\]]+\]")
_BOLD_ITALIC = re.compile(r"'{2,5}")
_HTML_TAG = re.compile(r"</?[a-zA-Z][^>]*>")
_MAGIC = re.compile(r"__[A-Z]+__")
_HEADING = re.compile(r"^(={2,6})\s*(.*?)\s*\1\s*$", re.M)
_LIST_PREFIX = re.compile(r"^[*#:;]+\s*", re.M)
_BLANKS = re.compile(r"\n{3,}")
_SPACES = re.compile(r"[ \t]{2,}")
_EMPTY_PARENS = re.compile(r"\(\s*[,;]?\s*\)")

_DISAMBIG = re.compile(r"\{\{\s*(disambig|disambiguation|dab|hndis|geodis|surname)\b", re.I)


def is_disambiguation(raw: str) -> bool:
    return bool(_DISAMBIG.search(raw))


def _repeat(pattern: re.Pattern, repl: str, text: str, limit: int = 12) -> str:
    """Apply innermost-first until stable (templates and tables nest)."""
    for _ in range(limit):
        new = pattern.sub(repl, text)
        if new == text:
            break
        text = new
    return text


def clean(raw: str) -> str:
    t = _COMMENT.sub("", raw)
    t = _REF_PAIR.sub("", t)
    t = _REF_SELF.sub("", t)
    t = _DROP_TAGS.sub("", t)
    t = _repeat(_TEMPLATE, "", t)
    t = _repeat(_TABLE, "", t)
    t = _FILE_LINK.sub("", t)
    t = _CATEGORY.sub("", t)
    t = _INTERWIKI.sub("", t)
    t = _LINK_PIPED.sub(r"\1", t)
    t = _LINK.sub(r"\1", t)
    t = _EXT_LABEL.sub(r"\1", t)
    t = _EXT_BARE.sub("", t)
    t = _BOLD_ITALIC.sub("", t)
    t = _HTML_TAG.sub("", t)
    t = _MAGIC.sub("", t)
    t = html.unescape(t).replace(" ", " ")
    t = _LIST_PREFIX.sub("", t)
    t = _EMPTY_PARENS.sub("", t)
    t = _SPACES.sub(" ", t)
    t = _BLANKS.sub("\n\n", t)
    return t.strip()


def sections(raw: str) -> list[tuple[str, str]]:
    """Clean wikitext and return [(heading, text)], lead section first ('' heading).
    Reference-type sections and everything nested under them are dropped."""
    text = clean(raw)
    out: list[tuple[str, str]] = []
    pos = 0
    heading = ""
    skip_level = None  # when inside a skipped section, its heading level
    level = 1
    for m in _HEADING.finditer(text):
        body = text[pos:m.start()].strip()
        if body and skip_level is None:
            out.append((heading, body))
        level = len(m.group(1))
        heading = m.group(2).strip()
        if skip_level is not None and level <= skip_level:
            skip_level = None
        if skip_level is None and heading.lower() in SKIP_SECTIONS:
            skip_level = level
        pos = m.end()
    body = text[pos:].strip()
    if body and skip_level is None:
        out.append((heading, body))
    return out
