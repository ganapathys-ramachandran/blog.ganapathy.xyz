"""Run: python3 -m unittest discover tests"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import import_blogger as ib  # noqa: E402


def entry(title="Hello", path="/2013/02/hello.html", content="<p>Hi</p>", tags=()):
    return {
        "title": {"$t": title},
        "published": {"$t": "2013-02-01T10:00:00.000-08:00"},
        "updated": {"$t": "2013-02-02T10:00:00.000-08:00"},
        "link": [{"rel": "alternate", "href": "https://blog.ganapathy.xyz" + path}],
        "category": [{"term": t} for t in tags],
        "content": {"$t": content},
    }


def front(text: str) -> dict:
    return json.loads(text.split("\n\n", 1)[0])


class SanitizeTest(unittest.TestCase):
    def test_drops_scripts_and_handlers(self):
        out = ib.sanitize('<p onclick="x()">a<script>alert(1)</script>b</p><iframe src="x"></iframe>')
        self.assertEqual(out, "<p>ab</p>")

    def test_blocks_dangerous_urls(self):
        out = ib.sanitize('<a href="javascript:alert(1)">x</a><a href=" JaVaScRiPt:1">y</a><img src="data:image/png;base64,AA">')
        self.assertNotIn("javascript", out.lower())
        self.assertNotIn("data:", out)

    def test_unwraps_unknown_tags_and_strips_styles(self):
        out = ib.sanitize('<span style="color:red"><font face="x">text</font></span>')
        self.assertEqual(out, "text")

    def test_external_links_get_rel(self):
        out = ib.sanitize('<a href="https://example.com">x</a>')
        self.assertEqual(out, '<a href="https://example.com" rel="noopener noreferrer">x</a>')

    def test_old_blog_links_become_relative(self):
        out = ib.sanitize('<a href="http://blog.ganapathy.xyz/2013/03/x.html#c">x</a>')
        self.assertEqual(out, '<a href="/2013/03/x.html#c">x</a>')

    def test_preserves_code_and_entities(self):
        out = ib.sanitize("<pre><code>if a &lt; b &amp;&amp; c {}</code></pre>")
        self.assertEqual(out, "<pre><code>if a &lt; b &amp;&amp; c {}</code></pre>")

    def test_escapes_raw_text(self):
        self.assertEqual(ib.sanitize("a < b"), "a &lt; b")

    def test_closes_unbalanced_tags(self):
        self.assertEqual(ib.sanitize("<ul><li>a<li>b"), "<ul><li>a<li>b</li></li></ul>")

    def test_collapses_br_runs(self):
        self.assertEqual(ib.sanitize("a<br><br><br><br>b"), "a<br><br>b")


class CodeParagraphTest(unittest.TestCase):
    def test_converts_and_reindents_go(self):
        src = "<p>// Secure\nfunc F() error {\nif x {\nreturn nil\n}\nreturn err\n}</p>"
        self.assertEqual(
            ib.fix_code_paragraphs(src),
            "<pre><code>// Secure\nfunc F() error {\n    if x {\n        return nil\n    }\n    return err\n}</code></pre>",
        )

    def test_restores_markdown_stars_eaten_as_emphasis(self):
        out = ib.fix_code_paragraphs("<p>func F(c <em>kafka.Consumer, p</em>Producer) {\n}</p>")
        self.assertIn("func F(c *kafka.Consumer, p*Producer) {", out)
        self.assertNotIn("<em>", out)

    def test_merges_dangling_brace_into_previous_block(self):
        out = ib.fix_code_paragraphs("<pre><code>func F() {\n    x()\n</code></pre>\n<p>}</p>")
        self.assertEqual(out, "<pre><code>func F() {\n    x()\n}</code></pre>")

    def test_leaves_prose_and_yaml_indentation_alone(self):
        prose = "<p>If you use Go, it is great.</p><p>For example see <a href=\"/x\">this\npost</a></p>"
        self.assertEqual(ib.fix_code_paragraphs(prose), prose)
        yaml = "<p>apiVersion: v1\nkind: Service</p>"
        self.assertEqual(ib.fix_code_paragraphs(yaml), "<pre><code>apiVersion: v1\nkind: Service</code></pre>")

    def test_braces_in_strings_and_comments_do_not_shift_depth(self):
        out = ib.fix_code_paragraphs('<p>func F() {\nfmt.Println("{") // {\nx()\n}</p>')
        self.assertIn('\n    x()\n}', out)


class ConvertTest(unittest.TestCase):
    def test_keeps_original_url_and_dates(self):
        name, text = ib.convert_entry(entry())
        self.assertEqual(name, "2013-02-hello.html")
        f = front(text)
        self.assertEqual(f["url"], "/2013/02/hello.html")
        self.assertEqual(f["date"], "2013-02-01T10:00:00.000-08:00")
        self.assertTrue(text.rstrip().endswith("<p>Hi</p>"))

    def test_title_normalized_or_derived_from_slug(self):
        self.assertEqual(front(ib.convert_entry(entry(title="  AI  "))[1])["title"], "AI")
        self.assertEqual(front(ib.convert_entry(entry(title="", path="/2025/05/neo4j-quirks.html"))[1])["title"], "Neo4j Quirks")

    def test_drops_seo_tags(self):
        f = front(ib.convert_entry(entry(tags=["ganumurali", "Ganapathy Subramanian", "Design Patterns"]))[1])
        self.assertEqual(f["tags"], ["Design Patterns"])

    def test_untitled_post_promotes_leading_heading(self):
        name, text = ib.convert_entry(entry(title="", content="<h2>🧠 Neo4j Quirks: Know This</h2><p>Body</p>"))
        self.assertEqual(front(text)["title"], "Neo4j Quirks: Know This")
        self.assertNotIn("<h2>", text)

    def test_rejects_unexpected_paths(self):
        with self.assertRaises(ValueError):
            ib.convert_entry(entry(path="/p/about.html"))


if __name__ == "__main__":
    unittest.main()
