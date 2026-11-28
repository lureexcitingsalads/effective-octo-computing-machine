"""Search across every enabled pack and merge the results."""

from __future__ import annotations

import os
import re
from pathlib import Path

from .store import Hit, Pack

STOPWORDS = set("""
a about above after again against all am an and any are as at be because been before
being below between both but by can could did do does doing down during each few for
from further had has have having he her here hers herself him himself his how i if in
into is it its itself just me more most my myself no nor not now of off on once only or
other our ours ourselves out over own same she should so some such than that the their
theirs them themselves then there these they this those through to too under until up
very was we were what when where which while who whom why will with would you your yours
yourself yourselves tell explain describe please whats hows difference vs versus
""".split())

_WORD = re.compile(r"[\w][\w'\-]*", re.UNICODE)


def default_packs_dir() -> Path:
    return Path(os.environ.get("KB_PACKS", Path(__file__).resolve().parent.parent / "packs"))


def fts_query(question: str) -> str | None:
    """Plain-English question -> safe FTS5 query: OR of quoted keywords.
    BM25 then rewards chunks that contain more (and rarer) of the terms."""
    terms = []
    for w in _WORD.findall(question.lower()):
        w = w.strip("'-")
        if len(w) > 1 and w not in STOPWORDS and w not in terms:
            terms.append(w)
    if not terms:
        return None
    return " OR ".join('"' + t.replace('"', "") + '"' for t in terms)


def load_packs(packs_dir: Path | None = None, names: list[str] | None = None) -> list[Pack]:
    packs_dir = Path(packs_dir or default_packs_dir())
    packs = [Pack(p) for p in sorted(packs_dir.glob("*.kbpack"))]
    if names:
        wanted = set(names)
        packs = [p for p in packs if p.name in wanted or p.path.stem in wanted]
        missing = wanted - {p.name for p in packs} - {p.path.stem for p in packs}
        if missing:
            raise SystemExit(f"pack(s) not found in {packs_dir}: {', '.join(sorted(missing))}")
    return packs


def search(packs: list[Pack], question: str, k: int = 6, per_pack: int = 20) -> list[Hit]:
    """Reciprocal-rank fusion across packs.

    BM25 scores from different packs aren't comparable (a 6-million-article
    Wikipedia vs. a 40-file shop-manual pack), so we merge by *rank* instead,
    scaled by each pack's ``weight`` from its manifest. A specialist pack with
    weight 1.5 will out-rank Wikipedia on topics both cover.
    """
    q = fts_query(question)
    if not q:
        return []
    scored: list[tuple[float, Hit]] = []
    for pack in packs:
        for rank, hit in enumerate(pack.search(q, per_pack)):
            scored.append((pack.weight / (60 + rank), hit))
    scored.sort(key=lambda x: -x[0])

    out: list[Hit] = []
    per_doc: dict[tuple[str, str], int] = {}
    for _, hit in scored:
        key = (hit.pack, hit.title)
        if per_doc.get(key, 0) >= 2:  # keep results diverse
            continue
        per_doc[key] = per_doc.get(key, 0) + 1
        out.append(hit)
        if len(out) >= k:
            break
    return out
