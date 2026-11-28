# Offline LLM — base + knowledge packs

A fully offline question-answering assistant: a free open-weight model runs on
your own machine and answers from a local library of **knowledge packs**,
citing its sources. Wikipedia (text only) is the base pack. Mechanical,
programming or anything else you care about are extra packs you can add or
remove at any time.

```
            ┌──────────────────────── packs/ ────────────────────────┐
question ─▶ │ enwiki.kbpack   mechanical.kbpack   programming.kbpack │ ─▶ top passages
            └────────────────────────────────────────────────────────┘        │
                                                                              ▼
                          local model (Ollama / llama.cpp) ◀── "answer from these, cite [n]"
                                                                              │
                                                                              ▼
                                                                answer + numbered sources
```

## Why not train our own model from scratch?

We could, but it wouldn't be useful. All of English Wikipedia is ~4–5 billion
tokens. A model trained only on that, on hardware we can afford, produces
fluent nonsense and can't follow instructions or reason. Today's free models
(Qwen, Llama, Gemma, Mistral…) were trained on trillions of tokens, and they
already handle language and reasoning. What they lack is reliable *facts*,
which is exactly what Wikipedia and our packs provide.

This approach (retrieval-augmented generation) also means:

- **Packs are plug-in.** Drop a `.kbpack` into `packs/` and it's live. No retraining.
- **Answers cite sources**, so you can check them. That matters for torque specs and safety procedures.
- **The model is swappable.** When a better small model comes out, `ollama pull` it and you're done.

A fine-tuned model can come later, to teach a house style or shop terminology,
on top of the same packs.

## Quick start

Needs Python 3.10+ and nothing else for the core.

```bash
cd offline-llm

# 1. Build the sample packs
python3 -m kb build-pack packs-src/mechanical-starter
python3 -m kb build-pack packs-src/programming-starter
python3 -m kb list

# 2. Search works immediately, no model needed
python3 -m kb search "pump whining and foamy oil"

# 3. Install a local model (one-time, needs internet), then go offline
#    https://ollama.com  ->  install, then:
ollama pull qwen3:8b            # ~5 GB; or qwen3:4b / llama3.1:8b / gemma3:4b
python3 -m kb ask "why is my diesel blowing black smoke?"
python3 -m kb chat               # interactive
```

Use `--packs mechanical-starter,enwiki` to limit a question to certain packs,
and `--model` / `--url` to pick another model or server. Any OpenAI-compatible
server works, e.g. `llama-server -m model.gguf --port 8080` with
`--url http://localhost:8080/v1`. You can also set `KB_MODEL`, `KB_LLM_URL` and
`KB_PACKS` as environment variables.

## Adding Wikipedia (the base pack)

Download a dump from <https://dumps.wikimedia.org/>. The `pages-articles` file
is text only, with no images.

| Dump | Download | Use |
|---|---|---|
| `simplewiki-latest-pages-articles.xml.bz2` | ~350 MB | **Start here.** Builds in minutes; good for testing |
| `enwiki-latest-pages-articles.xml.bz2` | ~24 GB | All of English Wikipedia, ~6.9M articles |

```bash
mkdir -p dumps && cd dumps
wget https://dumps.wikimedia.org/simplewiki/latest/simplewiki-latest-pages-articles.xml.bz2
cd ..
python3 -m kb ingest-wiki dumps/simplewiki-latest-pages-articles.xml.bz2

# Quick look at the first 5,000 articles of the full dump:
python3 -m kb ingest-wiki dumps/enwiki-latest-pages-articles.xml.bz2 --limit 5000 --name enwiki-test
```

The ingester reads the `.bz2` directly, with no need to unpack 100 GB of XML.
It uses all but one CPU core and keeps memory use flat. It also skips
redirects, talk pages and disambiguation pages, and strips infoboxes,
reference lists, tables and markup. If a build is interrupted, it leaves no
half-built pack behind.

**Full English Wikipedia is untested at full scale so far.** Expect it to run
for several hours (leave it overnight) and to produce a pack of very roughly
30–50 GB. Budget ~80 GB of free disk while it builds.

The same command works on **any MediaWiki dump**. Wikibooks, for example, has
whole books on automotive repair, electronics and programming:

```bash
python3 -m kb ingest-wiki enwikibooks-latest-pages-articles.xml.bz2 \
    --site https://en.wikibooks.org/wiki/ --weight 1.3
```

## Making a knowledge pack

A pack is just a folder of documents plus a `pack.json`:

```
packs-src/hdm-hydraulics/
    pack.json
    pumps.md
    valves/relief-valves.md
    cat-320-service-manual.pdf      # pip install pypdf
    notes.txt
    saved-page.html
```

```json
{
  "name": "hdm-hydraulics",
  "title": "HDM hydraulics notes",
  "version": "0.1.0",
  "license": "Own content",
  "weight": "1.5"
}
```

```bash
python3 -m kb build-pack packs-src/hdm-hydraulics
```

- **Markdown is split on headings**, so search results read like `Hydraulics Basics > Cavitation versus aeration`. Well-structured notes give the best results.
- **`weight`** sets how much a pack is trusted over others. When a specialist pack and Wikipedia both match, a weight of 1.5 wins. Wikipedia defaults to 1.0.
- The output `packs/<name>.kbpack` is one self-contained SQLite file. Copy it to a USB stick and share it, and it works on any other install.

Good sources for packs: your own course notes, service manuals (PDF), the
Python docs (downloadable as HTML), DevDocs exports, Wikibooks dumps, and Stack
Exchange data dumps (planned, see the roadmap).

## Hardware

| | Minimum | Comfortable |
|---|---|---|
| RAM | 8 GB (4B model) | 16 GB+ (8B model) |
| GPU | none, CPU works but is slow (~3–10 words/s) | any recent GPU with 8 GB+ VRAM |
| Disk | 10 GB without full Wikipedia | 100 GB with full Wikipedia |

Search itself is instant on any machine. The model's writing is the slow part.

## How it works

- **`kb/store.py`** — the `.kbpack` format: SQLite with an FTS5 full-text index using BM25 ranking, plus the pack's manifest.
- **`kb/mediawiki.py`, `kb/wikitext.py`** — stream and clean MediaWiki dumps.
- **`kb/packs.py`** — build packs from `.md`, `.txt`, `.html` and `.pdf` files.
- **`kb/chunking.py`** — split text into ~200–350-word passages that never cross a section boundary.
- **`kb/retrieve.py`** — turn the question into keywords, search every pack, and merge the results by rank, with pack weights.
- **`kb/llm.py`, `kb/ask.py`** — call the local model over the OpenAI-compatible API with a "cite your sources" prompt. The hidden reasoning that thinking models emit is stripped.

Tests: `python3 -m unittest discover -s tests`

## Roadmap

1. **Semantic search**: add local embeddings alongside keyword search, so "engine won't turn over" also finds "cranking" articles.
2. **Stack Exchange ingester**: Stack Overflow, Mechanics SE and Electrical Engineering SE are a goldmine for a programming or mechanical pack (CC BY-SA, on archive.org).
3. **Infobox facts**: keep key/value data (engine specs, populations, dates) that the cleaner currently drops.
4. **Simple web UI** so it can be used from a phone or tablet on the shop network.
5. **Pack registry**: version numbers and a `kb install` command for sharing packs.
6. **Optional LoRA fine-tune** for shop vocabulary and answer style.
