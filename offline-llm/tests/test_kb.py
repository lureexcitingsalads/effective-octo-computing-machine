"""Run from offline-llm/:  python -m unittest discover -s tests"""

import bz2
import http.server
import json
import tempfile
import threading
import unittest
from pathlib import Path

from kb import ask, llm, mediawiki, packs, retrieve, wikitext
from kb.chunking import chunk_text

ROOT = Path(__file__).resolve().parent.parent

LEAD = " ".join(["A hydraulic pump converts mechanical power into hydraulic energy."] * 6)

DUMP = f"""<mediawiki xmlns="http://www.mediawiki.org/xml/export-0.11/">
  <siteinfo><sitename>Wikipedia</sitename></siteinfo>
  <page><title>Hydraulic pump</title><ns>0</ns><id>1</id>
    <revision><text>{{{{Short description|Device}}}}
{{{{Infobox machine|name=Pump|{{{{nested|x}}}}}}}}
'''Hydraulic pumps''' are used in [[hydraulics|hydraulic]] drive systems.&lt;ref&gt;{{{{cite book|title=X}}}}&lt;/ref&gt; {LEAD}
[[File:Pump.jpg|thumb|A [[gear pump]] cutaway]]
== Types ==
=== Gear pumps ===
[[Gear pump]]s are simple and robust fixed displacement pumps used on many [[tractor]]s and loaders. They tolerate contamination well and are cheap to make.
{{| class="wikitable"
|-
| cell || cell
|}}
== References ==
{{{{reflist}}}} Some reference junk that should be dropped entirely from the index.
[[Category:Pumps]]</text></revision></page>
  <page><title>Pump (redirect)</title><ns>0</ns><id>2</id><redirect title="Hydraulic pump"/>
    <revision><text>#REDIRECT [[Hydraulic pump]]</text></revision></page>
  <page><title>Talk:Hydraulic pump</title><ns>1</ns><id>3</id>
    <revision><text>Talk page text that must not be indexed because it is not an article.</text></revision></page>
  <page><title>Pump (disambiguation)</title><ns>0</ns><id>4</id>
    <revision><text>'''Pump''' may refer to many things in many contexts. {{{{disambiguation}}}}</text></revision></page>
</mediawiki>"""


class WikitextTests(unittest.TestCase):
    def test_clean_strips_markup(self):
        t = wikitext.clean("'''Bold''' [[Target|label]] {{a|{{b}}}} x<ref>r</ref> [http://e.com site] &amp;")
        self.assertEqual(t, "Bold label x site &")

    def test_sections_skip_references(self):
        secs = wikitext.sections("Lead text.\n== History ==\nOld.\n== References ==\nJunk\n=== Sub ===\nMore junk\n== Later ==\nKeep")
        self.assertEqual([h for h, _ in secs], ["", "History", "Later"])


class ChunkTests(unittest.TestCase):
    def test_long_text_is_split(self):
        text = "\n\n".join(" ".join(["word"] * 120) + "." for _ in range(10))
        chunks = chunk_text(text)
        self.assertGreater(len(chunks), 2)
        self.assertTrue(all(len(c.split()) <= 350 for c in chunks))


class EndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = Path(cls.tmp.name)
        dump = d / "testwiki-pages-articles.xml.bz2"
        dump.write_bytes(bz2.compress(DUMP.encode()))
        mediawiki.ingest(str(dump), str(d / "packs" / "testwiki.kbpack"), {"name": "testwiki"}, workers=1)
        packs.build(str(ROOT / "packs-src" / "mechanical-starter"), str(d / "packs" / "mechanical-starter.kbpack"))
        cls.packs = retrieve.load_packs(d / "packs")

    @classmethod
    def tearDownClass(cls):
        for p in cls.packs:
            p.close()
        cls.tmp.cleanup()

    def test_wiki_pack_contents(self):
        wiki = next(p for p in self.packs if p.name == "testwiki")
        self.assertEqual(wiki.meta["doc_count"], "1")  # redirect, talk, disambig all skipped
        bodies = " ".join(r[0] for r in wiki.conn.execute("SELECT body FROM chunks"))
        for junk in ("Infobox", "cite book", "reference junk", "wikitable", "Category", "[["):
            self.assertNotIn(junk, bodies)
        self.assertIn("Gear pumps are simple", bodies)

    def test_search_merges_packs(self):
        hits = retrieve.search(self.packs, "what causes pump cavitation?")
        self.assertTrue(hits)
        self.assertEqual(hits[0].pack, "mechanical-starter")
        self.assertIn("Cavitation", hits[0].section)

    def test_query_with_fts_syntax_is_safe(self):
        retrieve.search(self.packs, 'pump" OR NEAR( AND * -gear')  # must not raise

    def test_ask_against_fake_server(self):
        hits = retrieve.search(self.packs, "gear pump")
        messages = ask.build_messages("gear pump?", hits)
        self.assertIn("[1]", messages[-1]["content"])

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                assert body["stream"] is True
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for piece in ["<think>hidden", " reasoning</think>", "Gear pumps ", "are robust [1]."]:
                    chunk = {"choices": [{"delta": {"content": piece}}]}
                    self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
                self.wfile.write(b"data: [DONE]\n\n")

            def log_message(self, *a):
                pass

        srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            url = f"http://127.0.0.1:{srv.server_port}/v1"
            text = "".join(ask.strip_thinking(llm.chat_stream(messages, model="x", base_url=url)))
        finally:
            srv.shutdown()
            srv.server_close()
        self.assertEqual(text, "Gear pumps are robust [1].")

    def test_unreachable_server_gives_help(self):
        with self.assertRaises(llm.LLMUnavailable):
            list(llm.chat_stream([], base_url="http://127.0.0.1:9/v1", timeout=2))


if __name__ == "__main__":
    unittest.main()
