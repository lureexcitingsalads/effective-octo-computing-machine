"""The .kbpack file format: one SQLite database per knowledge pack.

Tables
------
meta(key, value)          manifest fields (name, title, version, license, ...)
docs(id, title, source)   one row per article / file
chunks (FTS5)             title, section, body, doc_id — BM25-searchable
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

FORMAT_VERSION = "1"

_SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE docs(id INTEGER PRIMARY KEY, title TEXT NOT NULL, source TEXT);
CREATE VIRTUAL TABLE chunks USING fts5(
    title, section, body, doc_id UNINDEXED,
    tokenize = 'porter unicode61 remove_diacritics 2'
);
"""

# Column weights for bm25(): a match in the title counts far more than in the body.
_BM25 = "bm25(chunks, 6.0, 2.0, 1.0)"


class PackWriter:
    """Builds a pack into ``<out>.partial`` and renames it into place on success,
    so an interrupted multi-hour Wikipedia build never leaves a broken pack."""

    def __init__(self, out: str | os.PathLike, manifest: dict, overwrite: bool = False):
        self.out = Path(out)
        if self.out.exists() and not overwrite:
            raise FileExistsError(f"{self.out} exists (use --overwrite)")
        self.out.parent.mkdir(parents=True, exist_ok=True)
        self.tmp = self.out.with_suffix(self.out.suffix + ".partial")
        if self.tmp.exists():
            self.tmp.unlink()
        self.manifest = dict(manifest)
        self.conn = sqlite3.connect(self.tmp)
        self.conn.executescript(
            "PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF; PRAGMA cache_size=-200000;"
        )
        self.conn.executescript(_SCHEMA)
        self.n_docs = 0
        self.n_chunks = 0
        self._pending = 0

    def add_doc(self, title: str, source: str | None, chunks: list[tuple[str, str]]) -> None:
        if not chunks:
            return
        cur = self.conn.execute("INSERT INTO docs(title, source) VALUES (?, ?)", (title, source))
        doc_id = cur.lastrowid
        self.conn.executemany(
            "INSERT INTO chunks(title, section, body, doc_id) VALUES (?, ?, ?, ?)",
            [(title, section, body, doc_id) for section, body in chunks],
        )
        self.n_docs += 1
        self.n_chunks += len(chunks)
        self._pending += 1
        if self._pending >= 5000:
            self.conn.commit()
            self._pending = 0

    def close(self) -> Path:
        meta = {
            **self.manifest,
            "format_version": FORMAT_VERSION,
            "built_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "doc_count": str(self.n_docs),
            "chunk_count": str(self.n_chunks),
        }
        self.conn.executemany(
            "INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)",
            [(k, v if isinstance(v, str) else json.dumps(v)) for k, v in meta.items()],
        )
        self.conn.commit()
        self.conn.execute("INSERT INTO chunks(chunks) VALUES ('optimize')")
        self.conn.commit()
        self.conn.close()
        os.replace(self.tmp, self.out)
        return self.out

    def abort(self) -> None:
        try:
            self.conn.close()
        finally:
            if self.tmp.exists():
                self.tmp.unlink()


@dataclass
class Hit:
    pack: str
    title: str
    section: str
    body: str
    source: str | None
    score: float  # raw bm25 (lower = better) within its own pack


class Pack:
    def __init__(self, path: str | os.PathLike):
        self.path = Path(path)
        self.conn = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True, check_same_thread=False)
        self.meta = dict(self.conn.execute("SELECT key, value FROM meta"))
        self.name = self.meta.get("name") or self.path.stem
        try:
            self.weight = float(self.meta.get("weight", "1.0"))
        except ValueError:
            self.weight = 1.0

    def search(self, fts_query: str, k: int = 8) -> list[Hit]:
        rows = self.conn.execute(
            f"""SELECT c.title, c.section, c.body, d.source, {_BM25} AS s
                FROM chunks c JOIN docs d ON d.id = c.doc_id
                WHERE chunks MATCH ? ORDER BY s LIMIT ?""",
            (fts_query, k),
        ).fetchall()
        return [Hit(self.name, t, sec, b, src, s) for t, sec, b, src, s in rows]

    def close(self) -> None:
        self.conn.close()
