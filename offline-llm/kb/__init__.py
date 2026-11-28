"""kb — an offline knowledge base + local LLM ("base + knowledge packs").

Every knowledge pack is a single SQLite file (``*.kbpack``) holding a
full-text (FTS5/BM25) index of chunked documents. Wikipedia is just the
biggest pack. Questions are answered by retrieving the best chunks across
the enabled packs and handing them to a local model (Ollama, llama.cpp
server, or any OpenAI-compatible endpoint) with instructions to cite them.
"""

__version__ = "0.1.0"
