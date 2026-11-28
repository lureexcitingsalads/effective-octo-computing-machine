"""Stream a MediaWiki XML dump (Wikipedia, Wikibooks, Wikiversity, ...) into a pack.

Works directly on the compressed ``*-pages-articles.xml.bz2`` (or .xml / .gz)
without unpacking it. Memory stays flat regardless of dump size; parsing is
spread across CPU cores.
"""

from __future__ import annotations

import bz2
import gzip
import multiprocessing as mp
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote

from . import wikitext
from .chunking import chunk_sections
from .store import PackWriter


def _open(path: str):
    if path.endswith(".bz2"):
        return bz2.open(path, "rb")
    if path.endswith(".gz"):
        return gzip.open(path, "rb")
    return open(path, "rb")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def iter_pages(path: str):
    """Yield (title, wikitext) for every main-namespace, non-redirect page."""
    with _open(path) as f:
        ctx = ET.iterparse(f, events=("start", "end"))
        _, root = next(ctx)
        for event, elem in ctx:
            if event != "end" or _local(elem.tag) != "page":
                continue
            title = ns = text = None
            redirect = False
            for child in elem.iter():
                name = _local(child.tag)
                if name == "title":
                    title = child.text
                elif name == "ns":
                    ns = child.text
                elif name == "redirect":
                    redirect = True
                elif name == "text":
                    text = child.text
            if ns == "0" and not redirect and title and text:
                yield title, text
            root.clear()  # drop finished pages so memory doesn't grow


def _process(item):
    title, raw = item
    if wikitext.is_disambiguation(raw) or title.endswith("(disambiguation)"):
        return None
    try:
        chunks = chunk_sections(wikitext.sections(raw))
    except Exception:  # one pathological page must not kill a 6-hour build
        return None
    return (title, chunks) if chunks else None


def ingest(
    dump: str,
    out: str,
    manifest: dict,
    site_url: str = "https://en.wikipedia.org/wiki/",
    limit: int | None = None,
    workers: int | None = None,
    overwrite: bool = False,
) -> Path:
    workers = workers or max(1, (mp.cpu_count() or 2) - 1)
    writer = PackWriter(out, manifest, overwrite=overwrite)
    start = time.time()
    seen = 0

    def pages():
        nonlocal seen
        for p in iter_pages(dump):
            seen += 1
            yield p
            if limit and seen >= limit:
                return

    try:
        if workers == 1:
            results = map(_process, pages())
            pool = None
        else:
            pool = mp.Pool(workers)
            results = pool.imap(_process, pages(), chunksize=64)
        done = 0
        for res in results:
            done += 1
            if res:
                title, chunks = res
                writer.add_doc(title, site_url + quote(title.replace(" ", "_")), chunks)
            if done % 10000 == 0:
                rate = done / max(1e-9, time.time() - start)
                print(
                    f"\r  {done:,} pages read · {writer.n_docs:,} articles · "
                    f"{writer.n_chunks:,} chunks · {rate:,.0f} pages/s",
                    end="", file=sys.stderr, flush=True,
                )
        if pool:
            pool.close()
            pool.join()
        print(file=sys.stderr)
        print("  optimizing index (can take a while on big packs)...", file=sys.stderr)
        return writer.close()
    except BaseException:
        writer.abort()
        raise
