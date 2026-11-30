"""Checks on source content and, if present, the built site in public/.

    python3 -m unittest discover tests          # content checks
    hugo --minify && python3 -m unittest discover tests   # plus built-site checks
"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
POSTS = ROOT / "content" / "posts"
PUBLIC = ROOT / "public"
SECTIONS = {"Stack traces", "Learnings", "Experiments"}
UNSAFE = re.compile(r"<\s*(script|iframe|object|embed|style|form)\b|\son\w+\s*=|javascript:", re.I)


class ContentTest(unittest.TestCase):
    def test_html_posts_are_sanitized(self):
        for p in POSTS.glob("*.html"):
            self.assertIsNone(UNSAFE.search(p.read_text(encoding="utf-8")), f"unsafe markup in {p.name}")

    def test_imported_posts_keep_blogger_urls(self):
        urls = []
        for p in POSTS.glob("*.html"):
            front = json.loads(p.read_text(encoding="utf-8").split("\n\n", 1)[0])
            self.assertRegex(front["url"], r"^/\d{4}/\d{2}/[\w-]+\.html$", p.name)
            self.assertTrue(front["title"].strip(), p.name)
            urls.append(front["url"])
        self.assertEqual(len(urls), len(set(urls)), "duplicate URLs")
        self.assertGreaterEqual(len(urls), 41)

    def test_every_post_is_in_exactly_one_section(self):
        for p in POSTS.iterdir():
            text = p.read_text(encoding="utf-8")
            if p.suffix == ".html":
                cats = json.loads(text.split("\n\n", 1)[0]).get("categories", [])
            else:  # markdown posts with TOML front matter
                m = re.search(r"^categories\s*=\s*\[(.*?)\]", text, re.M)
                cats = re.findall(r'"([^"]+)"', m.group(1)) if m else []
            self.assertEqual(len(cats), 1, f"{p.name}: needs exactly one section, got {cats}")
            self.assertIn(cats[0], SECTIONS, p.name)


@unittest.skipUnless((PUBLIC / "index.html").exists(), "run `hugo` first to check the built site")
class BuiltSiteTest(unittest.TestCase):
    def test_every_imported_url_is_built(self):
        for p in POSTS.glob("*.html"):
            url = json.loads(p.read_text(encoding="utf-8").split("\n\n", 1)[0])["url"]
            self.assertTrue((PUBLIC / url.lstrip("/")).is_file(), f"missing {url}")

    def test_pages_have_csp_and_no_scripts(self):
        for page in PUBLIC.rglob("*.html"):
            text = page.read_text(encoding="utf-8")
            self.assertIn("Content-Security-Policy", text, page)
            self.assertNotRegex(text, r"<script\b", page)

    def test_section_pages_are_built(self):
        for slug in ("stack-traces", "learnings", "experiments"):
            self.assertTrue((PUBLIC / slug / "index.html").is_file(), slug)

    def test_feed_and_404_exist(self):
        self.assertTrue((PUBLIC / "index.xml").is_file())
        self.assertTrue((PUBLIC / "404.html").is_file())


if __name__ == "__main__":
    unittest.main()
