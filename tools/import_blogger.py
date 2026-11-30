#!/usr/bin/env python3
"""Import posts from a Blogger JSON feed into Hugo content files. Standard library only.

    curl -s 'https://blog.ganapathy.xyz/feeds/posts/default?alt=json&max-results=500' -o posts.json
    python3 tools/import_blogger.py posts.json content/posts

Each post becomes content/posts/<yyyy>-<mm>-<slug>.html with JSON front matter. The `url`
field keeps the original Blogger path (/yyyy/mm/slug.html) so existing links keep working.
Post HTML is passed through an allowlist sanitizer: unknown tags are unwrapped, script-like
tags are dropped with their contents, and only safe attributes/URL schemes survive.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

BLOG_HOSTS = {"blog.ganapathy.xyz", "programmers-insight.blogspot.com"}
# Labels that were only used for search-engine stuffing; not meaningful topics.
DROP_TAGS = {"ganumurali", "ganapathy subramanian", "ganu"}

ALLOWED_TAGS = {
    "p", "br", "div", "h1", "h2", "h3", "h4", "h5", "h6", "a", "strong", "b", "em", "i", "u",
    "ul", "ol", "li", "pre", "code", "blockquote", "table", "thead", "tbody", "tr", "td", "th",
    "img", "hr", "sup", "sub", "figure", "figcaption",
}
VOID_TAGS = {"br", "img", "hr"}
DROP_WITH_CONTENT = {"script", "style", "iframe", "object", "embed", "noscript", "template", "svg", "math", "form"}
ALLOWED_ATTRS = {"a": {"href", "title"}, "img": {"src", "alt", "title", "width", "height"}, "td": {"colspan", "rowspan"}, "th": {"colspan", "rowspan"}}
SAFE_SCHEMES = {"http", "https", "mailto", ""}


def _safe_url(value: str) -> str | None:
    v = value.strip()
    if re.match(r"^[\s\x00-\x1f]*(javascript|data|vbscript):", v, re.I):
        return None
    p = urlparse(v)
    if p.scheme.lower() not in SAFE_SCHEMES:
        return None
    if p.netloc.lower() in BLOG_HOSTS:  # make links to the old blog relative so they stay on-site
        return (p.path or "/") + (f"#{p.fragment}" if p.fragment else "")
    if v.startswith("//"):
        return "https:" + v
    return v


class Sanitizer(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.out: list[str] = []
        self._skip_depth = 0
        self._open: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in DROP_WITH_CONTENT:
            if tag not in VOID_TAGS:
                self._skip_depth += 1
            return
        if self._skip_depth or tag not in ALLOWED_TAGS:
            return
        kept = []
        for name, val in attrs:
            if name not in ALLOWED_ATTRS.get(tag, set()) or val is None:
                continue
            if name in ("href", "src"):
                val = _safe_url(val)
                if val is None:
                    continue
            kept.append(f' {name}="{html.escape(val, quote=True)}"')
        if tag == "a" and any(k.startswith(' href="http') for k in kept):
            kept.append(' rel="noopener noreferrer"')
        if tag == "img":
            kept.append(' loading="lazy"')
        self.out.append(f"<{tag}{''.join(kept)}>")
        if tag not in VOID_TAGS:
            self._open.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID_TAGS and self._open and self._open[-1] == tag:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag in DROP_WITH_CONTENT:
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if self._skip_depth or tag not in ALLOWED_TAGS or tag in VOID_TAGS:
            return
        if tag in self._open:  # close intermediates to keep output well-formed
            while self._open:
                t = self._open.pop()
                self.out.append(f"</{t}>")
                if t == tag:
                    break

    def handle_data(self, data):
        if not self._skip_depth:
            self.out.append(html.escape(data, quote=False))

    def handle_entityref(self, name):
        if not self._skip_depth:
            self.out.append(f"&{name};")

    def handle_charref(self, name):
        if not self._skip_depth:
            self.out.append(f"&#{name};")

    def close(self):
        super().close()
        while self._open:
            self.out.append(f"</{self._open.pop()}>")


def sanitize(fragment: str) -> str:
    s = Sanitizer()
    s.feed(fragment)
    s.close()
    out = "".join(s.out)
    out = re.sub(r"(?:<br>\s*){3,}", "<br><br>", out)  # Blogger loves stacks of <br>
    out = re.sub(r"<(p|div|span)>\s*(?:&nbsp;|\s)*</\1>", "", out)
    return out.strip()


_CODE_START = re.compile(
    r"\s*(//|/\*|#!|func |package |import |type |var |const |syntax |message |service |if |for |return |\}|\)"
    r"|[A-Za-z_][\w.]* :?= |kubectl |docker |helm |go |FROM |RUN |apiVersion:|kind:|SELECT |INSERT |CREATE )"
)
_PARA = re.compile(r"<p>((?:(?!</?p>).)*)</p>", re.S)


def _looks_like_code(text: str) -> bool:
    plain = re.sub(r"</?(em|strong|b|i|code)>", "", text)
    if "<" in re.sub(r"&lt;", "", plain):  # contains other markup (links etc.): treat as prose
        return False
    if plain.strip() == "}":
        return True
    return "\n" in plain and bool(_CODE_START.match(plain))


def _reindent(code: str) -> str:
    """Re-indent brace-delimited code by nesting depth (indentation was lost on Blogger)."""
    lines = code.split("\n")
    if any(l.startswith(("  ", "\t")) for l in lines) or lines[0].lstrip().startswith(("apiVersion:", "kind:")):
        return code  # already indented, or YAML where depth can't be inferred
    out, depth = [], 0
    for raw in lines:
        line = raw.strip()
        if not line:
            out.append("")
            continue
        lead = len(line) - len(line.lstrip("})]"))
        depth = max(0, depth - lead)
        out.append("    " * depth + line)
        s = re.sub(r'"(?:\\.|[^"\\])*"|`[^`]*`|//.*$', "", line)
        depth = max(0, depth + s.count("{") + s.count("(") + s.count("[") - s.count("}") - s.count(")") - s.count("]") + lead)
    return "\n".join(out)


def fix_code_paragraphs(body: str) -> str:
    """Turn <p> blocks that are really code into <pre><code>, merging adjacent pieces."""
    def to_code(text: str) -> str:
        text = re.sub(r"<em>(.*?)</em>", r"*\1*", text, flags=re.S)  # markdown '*' eaten as emphasis
        text = re.sub(r"<(strong|b)>(.*?)</\1>", r"**\2**", text, flags=re.S)
        text = re.sub(r"</?(i|code)>", "", text)
        return text

    end = "</code></pre>"
    result = ""
    pos = 0
    for m in _PARA.finditer(body):
        between = body[pos:m.start()]
        pos = m.end()
        if not _looks_like_code(m.group(1)):
            result += between + m.group(0)
            continue
        code = to_code(m.group(1))
        before = (result + between).rstrip()
        if before.endswith(end):  # directly follows a code block: it's a continuation
            result = before[: -len(end)].rstrip("\n") + "\n" + code + end
        else:
            result += between + "<pre><code>" + code + end
    result += body[pos:]
    return re.sub(
        r"<pre><code>(.*?)</code></pre>",
        lambda m: "<pre><code>" + _reindent(m.group(1)) + "</code></pre>",
        result,
        flags=re.S,
    )


def _alternate_url(entry: dict) -> str:
    for link in entry.get("link", []):
        if link.get("rel") == "alternate":
            return link["href"]
    raise ValueError("entry has no alternate link")


def _title_from_slug(slug: str) -> str:
    return " ".join(w.capitalize() for w in slug.replace("_", "-").split("-") if w)


def convert_entry(entry: dict) -> tuple[str, str]:
    """Return (filename, file contents) for one Blogger feed entry."""
    path = urlparse(_alternate_url(entry)).path
    m = re.fullmatch(r"/(\d{4})/(\d{2})/([A-Za-z0-9_-]+)\.html", path)
    if not m:
        raise ValueError(f"unexpected post path: {path}")
    year, month, slug = m.groups()
    body = fix_code_paragraphs(sanitize(entry.get("content", {}).get("$t", "")))
    title = " ".join(entry.get("title", {}).get("$t", "").split())
    if not title:  # untitled post: promote a leading heading, else derive from the slug
        h = re.match(r"\s*<h[1-3]>(.*?)</h[1-3]>\s*", body, re.S)
        heading = html.unescape(re.sub(r"<[^>]+>", "", h.group(1))).strip() if h else ""
        heading = re.sub(r"^[^\w]+", "", heading).strip()  # drop leading emoji/punctuation
        if heading:
            title, body = heading, body[h.end():]
        else:
            title = _title_from_slug(slug)
    tags = sorted({c["term"].strip() for c in entry.get("category", []) if c["term"].strip().lower() not in DROP_TAGS})
    front = {
        "title": title,
        "date": entry["published"]["$t"],
        "lastmod": entry.get("updated", {}).get("$t", entry["published"]["$t"]),
        "url": path,
        "tags": tags,
        "imported_from": "blogger",
    }
    return f"{year}-{month}-{slug}.html", json.dumps(front, indent=2, ensure_ascii=False) + "\n\n" + body + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("feed", type=Path)
    ap.add_argument("out_dir", type=Path)
    ap.add_argument("--force", action="store_true", help="overwrite existing files")
    a = ap.parse_args(argv)
    entries = json.loads(a.feed.read_text(encoding="utf-8"))["feed"].get("entry", [])
    a.out_dir.mkdir(parents=True, exist_ok=True)
    written = skipped = 0
    for e in entries:
        name, text = convert_entry(e)
        dest = a.out_dir / name
        if dest.exists() and not a.force:
            skipped += 1
            continue
        dest.write_text(text, encoding="utf-8")
        written += 1
    print(f"wrote {written}, skipped {skipped} existing", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
