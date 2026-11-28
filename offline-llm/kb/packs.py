"""Build a knowledge pack from a folder of your own documents.

A pack source folder looks like::

    packs-src/hdm-hydraulics/
        pack.json        # {"name": "hdm-hydraulics", "title": "...", ...}
        pumps.md
        valves/relief-valves.md
        service-manual.pdf   # needs `pip install pypdf`
        notes.txt
        page.html

Markdown is split on headings, so every chunk knows which section it is from.
"""

from __future__ import annotations

import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

from .chunking import chunk_sections
from .store import PackWriter

TEXT_EXT = {".md", ".markdown", ".txt", ".rst", ".html", ".htm", ".pdf"}
_MD_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$", re.M)


def _md_sections(text: str) -> tuple[str | None, list[tuple[str, str]]]:
    """Return (h1 title if any, [(heading path, text)])."""
    title = None
    out: list[tuple[str, str]] = []
    stack: list[tuple[int, str]] = []
    pos = 0
    path = ""
    for m in _MD_HEADING.finditer(text):
        body = text[pos:m.start()].strip()
        if body:
            out.append((path, body))
        level, head = len(m.group(1)), m.group(2).strip()
        if level == 1 and title is None:
            title = head
            stack = []
        else:
            stack = [(lv, h) for lv, h in stack if lv < level] + [(level, head)]
        path = " > ".join(h for _, h in stack)
        pos = m.end()
    body = text[pos:].strip()
    if body:
        out.append((path, body))
    return title, out


class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "nav", "header", "footer", "noscript"}
    BLOCK = {"p", "div", "li", "br", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "pre", "section"}

    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self.skip = 0
        self.title = None
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        if tag == "title":
            self._in_title = True
        if tag in self.BLOCK:
            self.parts.append("\n\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title = (self.title or "") + data.strip()
        elif not self.skip:
            self.parts.append(data)


def _read_pdf(path: Path) -> str:
    try:
        from pypdf import PdfReader  # optional dependency
    except ImportError:
        print(f"  skipping {path.name}: `pip install pypdf` to index PDFs", file=sys.stderr)
        return ""
    reader = PdfReader(str(path))
    return "\n\n".join((page.extract_text() or "") for page in reader.pages)


def load_document(path: Path) -> tuple[str, list[tuple[str, str]]]:
    """Return (title, [(section, text)]) for one source file."""
    ext = path.suffix.lower()
    fallback = path.stem.replace("-", " ").replace("_", " ").strip().title()
    if ext in {".md", ".markdown"}:
        h1, secs = _md_sections(path.read_text(encoding="utf-8", errors="replace"))
        return h1 or fallback, secs
    if ext in {".html", ".htm"}:
        p = _TextExtractor()
        p.feed(path.read_text(encoding="utf-8", errors="replace"))
        return p.title or fallback, [("", "".join(p.parts))]
    if ext == ".pdf":
        return fallback, [("", _read_pdf(path))]
    return fallback, [("", path.read_text(encoding="utf-8", errors="replace"))]


def read_manifest(src: Path) -> dict:
    mf = src / "pack.json"
    manifest = json.loads(mf.read_text()) if mf.exists() else {}
    manifest.setdefault("name", src.name)
    manifest.setdefault("title", manifest["name"])
    manifest.setdefault("version", "0.1.0")
    return manifest


def build(src: str, out: str, overwrite: bool = False) -> Path:
    src_path = Path(src)
    if not src_path.is_dir():
        raise NotADirectoryError(src)
    writer = PackWriter(out, read_manifest(src_path), overwrite=overwrite)
    try:
        for f in sorted(src_path.rglob("*")):
            if not f.is_file() or f.suffix.lower() not in TEXT_EXT:
                continue
            title, secs = load_document(f)
            chunks = chunk_sections(secs)
            writer.add_doc(title, str(f.relative_to(src_path)), chunks)
            print(f"  + {f.relative_to(src_path)} ({len(chunks)} chunks)", file=sys.stderr)
        return writer.close()
    except BaseException:
        writer.abort()
        raise
