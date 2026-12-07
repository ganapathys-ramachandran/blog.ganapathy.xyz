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
        self.assertGreaterEqual(len(urls), 40)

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

    def test_pages_have_csp_and_only_allowed_scripts(self):
        """Scripts must be external files from this site (or giscus); no inline JavaScript."""
        script_tag = re.compile(r"<script\b([^>]*)>(.*?)</script>", re.S | re.I)
        for page in PUBLIC.rglob("*.html"):
            if "pagefind" in page.parts:
                continue
            text = page.read_text(encoding="utf-8")
            self.assertIn("Content-Security-Policy", text, page)
            self.assertNotIn("'unsafe-inline'", text, page)
            self.assertNotIn("'unsafe-eval'", text, page)
            for attrs, body in script_tag.findall(text):
                self.assertFalse(body.strip(), f"inline script in {page}")
                src = re.search(r'src="?([^"\s>]+)', attrs)
                self.assertIsNotNone(src, f"script without src in {page}")
                self.assertTrue(
                    src.group(1).startswith("/js/") or src.group(1) == "https://giscus.app/client.js",
                    f"unexpected script {src.group(1)} in {page}",
                )

    def test_site_works_without_js(self):
        """Core content must not depend on JavaScript: posts render server-side."""
        post = PUBLIC / "2020/12/secure-coding-practices-in-go.html"
        text = post.read_text(encoding="utf-8")
        self.assertIn("<pre", text)
        self.assertIn("data-pagefind-body", text)

    def test_preview_cards_exist(self):
        for page in [PUBLIC / "index.html", PUBLIC / "2025/05/neo4j-quirks-what-you-should-know.html"]:
            m = re.search(r'og:image"? content="?https://blog\.ganapathy\.xyz/([^" >]+)', page.read_text(encoding="utf-8"))
            self.assertIsNotNone(m, page)
            self.assertTrue((PUBLIC / m.group(1)).is_file(), m.group(1))

    def test_long_posts_have_unique_toc_anchors(self):
        text = (PUBLIC / "2020/12/secure-coding-practices-in-go.html").read_text(encoding="utf-8")
        ids = re.findall(r'<h[23] id="?([^" >]+)', text)
        self.assertGreater(len(ids), 3)
        self.assertEqual(len(ids), len(set(ids)))
        for anchor in re.findall(r'class="?toc-h[23]"?><a href="?#([^" >]+)', text):
            self.assertIn(anchor, ids)

    def test_post_urls_are_html_files_not_directories(self):
        """New posts must be /yyyy/mm/name.html like the Blogger ones, never /name.html/."""
        bad = [p for p in PUBLIC.rglob("*.html") if p.is_dir()]
        self.assertEqual(bad, [], f"post URLs built as directories: {bad}")
        for p in POSTS.glob("*.md"):
            text = p.read_text(encoding="utf-8")
            if re.search(r"^draft\s*=\s*true", text, re.M):
                continue
            m = re.search(r"^date\s*=\s*(\d{4})-(\d{2})", text, re.M)
            self.assertIsNotNone(m, p.name)
            self.assertTrue((PUBLIC / m.group(1) / m.group(2) / f"{p.stem}.html").is_file(), p.name)

    def test_section_pages_are_built(self):
        for slug in ("stack-traces", "learnings", "experiments"):
            self.assertTrue((PUBLIC / slug / "index.html").is_file(), slug)

    def test_fun_projects_page_is_built_and_linked(self):
        page = (PUBLIC / "fun-projects" / "index.html").read_text(encoding="utf-8")
        for url in ("https://kids.amuse.chat", "https://kids.amuse.chat/study/ai/",
                    "https://kids.amuse.chat/study/coding/", "https://kids.amuse.chat/music/",
                    "https://kids.amuse.chat/games/",
                    "https://kids.amuse.chat/stories/", "https://kids.amuse.chat/art/"):
            self.assertRegex(page, r'href="?' + re.escape(url) + r'"?[ >]', url)
        self.assertNotRegex(page, r"(study|music)\.amuse\.chat", "old addresses are gone")
        home = (PUBLIC / "index.html").read_text(encoding="utf-8")
        self.assertRegex(home, r'href="?/fun-projects/"?[ >]', "header should link to Fun projects")

    def test_copyright_uses_the_full_name(self):
        home = (PUBLIC / "index.html").read_text(encoding="utf-8")
        self.assertRegex(home, r"© \d{4} <a [^>]*>Ganapathy Subramanian Ramachandran</a>")
        self.assertIn("<copyright>© Ganapathy Subramanian Ramachandran</copyright>", (PUBLIC / "index.xml").read_text(encoding="utf-8"))

    def test_feed_and_404_exist(self):
        self.assertTrue((PUBLIC / "index.xml").is_file())
        self.assertTrue((PUBLIC / "404.html").is_file())


if __name__ == "__main__":
    unittest.main()
