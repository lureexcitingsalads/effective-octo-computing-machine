"""Command line:  python -m kb <command> ...

  ingest-wiki DUMP        build a pack from a Wikipedia/Wikibooks XML dump
  build-pack  SRC_DIR     build a pack from a folder of .md/.txt/.html/.pdf
  list                    show installed packs
  search      "query"     retrieval only, no model needed
  ask         "question"  answer with a local LLM, citing sources
  chat                    interactive ask loop
"""

from __future__ import annotations

import argparse
import sys
import textwrap
from pathlib import Path

from . import ask as ask_mod
from . import llm, retrieve


def _packs_dir(args) -> Path:
    return Path(args.packs_dir) if args.packs_dir else retrieve.default_packs_dir()


def _selected(args):
    names = [n.strip() for n in args.packs.split(",")] if getattr(args, "packs", None) else None
    packs = retrieve.load_packs(_packs_dir(args), names)
    if not packs:
        raise SystemExit(f"no packs in {_packs_dir(args)} — build one first (see README)")
    return packs


def cmd_ingest_wiki(args):
    from . import mediawiki

    name = args.name or Path(args.dump).name.split("-")[0]  # enwiki-latest-... -> enwiki
    out = Path(args.out) if args.out else _packs_dir(args) / f"{name}.kbpack"
    manifest = {
        "name": name,
        "title": args.title or f"{name} (MediaWiki dump)",
        "version": Path(args.dump).name,
        "license": "CC BY-SA 4.0 — text from Wikimedia contributors",
        "source": args.site,
        "weight": str(args.weight),
    }
    print(f"Ingesting {args.dump} -> {out}", file=sys.stderr)
    path = mediawiki.ingest(
        args.dump, str(out), manifest, site_url=args.site, limit=args.limit,
        workers=args.workers, overwrite=args.overwrite,
    )
    print(f"done: {path} ({path.stat().st_size / 1e9:.2f} GB)")


def cmd_build_pack(args):
    from . import packs

    src = Path(args.src)
    manifest = packs.read_manifest(src)
    out = Path(args.out) if args.out else _packs_dir(args) / f"{manifest['name']}.kbpack"
    print(f"Building {src} -> {out}", file=sys.stderr)
    path = packs.build(str(src), str(out), overwrite=args.overwrite)
    print(f"done: {path}")


def cmd_list(args):
    packs = retrieve.load_packs(_packs_dir(args))
    if not packs:
        print(f"no packs in {_packs_dir(args)}")
        return
    for p in packs:
        m = p.meta
        size = p.path.stat().st_size / 1e6
        print(
            f"{p.name:<24} {int(m.get('doc_count', 0)):>9,} docs {int(m.get('chunk_count', 0)):>10,} chunks"
            f" {size:>9,.1f} MB  w={p.weight:g}  {m.get('title', '')}"
        )


def cmd_search(args):
    hits = retrieve.search(_selected(args), args.query, k=args.k)
    if not hits:
        print("no results")
    for i, h in enumerate(hits, 1):
        where = h.title + (f" > {h.section}" if h.section else "")
        print(f"[{i}] {where}   ({h.pack})")
        if h.source:
            print(f"    {h.source}")
        print(textwrap.indent(textwrap.shorten(h.body, 420), "    "), end="\n\n")


def _answer(question, packs, args, history=None):
    hits = retrieve.search(packs, question, k=args.k)
    messages = ask_mod.build_messages(question, hits, history)
    out = []
    try:
        for piece in ask_mod.strip_thinking(llm.chat_stream(messages, model=args.model, base_url=args.url)):
            print(piece, end="", flush=True)
            out.append(piece)
    except llm.LLMUnavailable as e:
        print(f"\n[model unavailable] {e}", file=sys.stderr)
        return None
    print()
    if hits:
        print("\nSources:")
        for i, h in enumerate(hits, 1):
            where = h.title + (f" > {h.section}" if h.section else "")
            print(f"  [{i}] {where} ({h.pack}){'  ' + h.source if h.source else ''}")
    return "".join(out)


def cmd_ask(args):
    if _answer(args.question, _selected(args), args) is None:
        sys.exit(2)


def cmd_chat(args):
    packs = _selected(args)
    print(f"packs: {', '.join(p.name for p in packs)} · model: {args.model} · Ctrl-D to quit")
    history: list[dict] = []
    while True:
        try:
            q = input("\n> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if not q:
            continue
        ans = _answer(q, packs, args, history[-4:])
        if ans is not None:
            # Keep only the bare Q/A in history; fresh sources are fetched each turn.
            history += [{"role": "user", "content": q}, {"role": "assistant", "content": ans}]


def main(argv=None):
    ap = argparse.ArgumentParser(prog="kb", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--packs-dir", help="where *.kbpack files live (default: ./packs or $KB_PACKS)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("ingest-wiki", help="build a pack from a MediaWiki XML dump")
    p.add_argument("dump", help="e.g. enwiki-latest-pages-articles.xml.bz2")
    p.add_argument("--out")
    p.add_argument("--name", help="pack name (default: from dump filename, e.g. enwiki)")
    p.add_argument("--title")
    p.add_argument("--site", default="https://en.wikipedia.org/wiki/", help="base URL for source links")
    p.add_argument("--weight", type=float, default=1.0)
    p.add_argument("--limit", type=int, help="stop after N pages (for a quick test)")
    p.add_argument("--workers", type=int, help="parser processes (default: CPUs - 1)")
    p.add_argument("--overwrite", action="store_true")
    p.set_defaults(func=cmd_ingest_wiki)

    p = sub.add_parser("build-pack", help="build a pack from a folder of documents")
    p.add_argument("src")
    p.add_argument("--out")
    p.add_argument("--overwrite", action="store_true")
    p.set_defaults(func=cmd_build_pack)

    p = sub.add_parser("list", help="list installed packs")
    p.set_defaults(func=cmd_list)

    for name, fn, arg, helptext in [
        ("search", cmd_search, "query", "retrieval only (no model needed)"),
        ("ask", cmd_ask, "question", "answer a question with the local model"),
        ("chat", cmd_chat, None, "interactive question loop"),
    ]:
        p = sub.add_parser(name, help=helptext)
        if arg:
            p.add_argument(arg)
        p.add_argument("--packs", help="comma-separated pack names (default: all)")
        p.add_argument("-k", type=int, default=6, help="number of source chunks")
        if name != "search":
            p.add_argument("--model", default=llm.DEFAULT_MODEL)
            p.add_argument("--url", default=llm.DEFAULT_URL, help="OpenAI-compatible base URL")
        p.set_defaults(func=fn)

    args = ap.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
