# blog.ganapathy.xyz (Programmer's Insight) — project context

Hugo blog migrated from Blogger on 2026-11-29. Snapshot tag: `snapshot-2026-11-29`.
Read `README.md` for everyday commands; this file records how it fits together and why.

## Stack
- Hugo 0.170.1 (Homebrew locally; pinned + sha256-verified in CI). Custom theme in `layouts/`
  (new template layout: `baseof.html`, `home.html`, `page.html`, `list.html`, `search.html`,
  `_partials/`), CSS in `assets/css/` (`main.css` + generated `syntax.css`). No npm in the repo.
- Content: `content/posts/*.html` = 41 imported Blogger posts (JSON front matter, sanitized HTML).
  New posts are Markdown via `hugo new content posts/<slug>.md` (archetype `archetypes/posts.md`).
- `tools/import_blogger.py`: one-off importer (allowlist sanitizer, recovers code that Blogger stored
  as `<p>`, re-indents brace code, promotes a heading when a title is empty). `tools/make_og_bases.py`
  regenerates `assets/og/*.png`.
- Tests: `hugo --gc --minify && python3 -m unittest discover tests` (29 tests). **Delete `public/`
  first** if `hugo server` is running: it can leave localhost URLs in `public/` and fail the og:image test.

## URLs (must not break)
- Posts keep Blogger paths `/yyyy/mm/slug.html` (pinned by `url` in front matter; new posts follow the
  same permalink). Tests check every imported URL is built.
- Sections: `/stack-traces/`, `/learnings/`, `/experiments/` (taxonomy `categories`, term permalink
  `/:slug/`, intros in `content/categories/*/_index.md`). Each post has exactly one (tests enforce).
  - Stack traces = thoughts, opinions, gotchas. Learnings = concepts/guides. Experiments = things built.
- `keywords` front matter drives "Keep reading" (related: keywords 90, categories 40, tags 80, date 10).

## Features (all live)
- Section cards on home, colored section labels, "In this post" outline (posts ≥5 min with ≥3
  headings; collapsed when >12 items; ids injected by `_partials/content-toc.html`), CSS-only reading
  progress bar, related posts, auto-generated 1200x630 og:image cards (`_partials/og-image.html`).
- Search: Pagefind 1.6.0 runs **only in CI** (`npx pagefind --site public`); local runs of npx were
  refused by the permission classifier, so test search on the live site. UI: `static/js/search.js`.
- `static/js/site.js`: copy buttons on code, "/" to search, visitor total.
- Comments: giscus (Discussions enabled; category Announcements; ids in `hugo.toml`).
- Ko-fi: `params.kofi = "ganapathy"` (old Blogger link was ko-fi.com/V3K6210DM3). Plain links only.
- Visitor counter: GoatCounter site `ganapathy` via no-JS pixel (`_partials/analytics.html`); footer
  shows GoatCounter `TOTAL.json` + `params.visitsOffset = 40000` (Blogger's count), fallback "40,000+".

## Security model
- CSP meta in `_partials/head.html`: scripts only from self (+ `wasm-unsafe-eval` for Pagefind) and
  giscus; `connect-src` self + the GoatCounter host; no inline scripts or styles. Tests enforce this.
- Imported HTML is allowed via `security.allowContent`; tests fail on script/iframe/on*/javascript:.

## Voice (user-approved copy)
- Home tagline: "Stack traces of my mind. No guarantees, but they compiled for me."
- Author bio: "By day I work on secure, distributed systems at Palo Alto Networks. Every now and then my
  mind segfaults, and the stack trace ends up here as a blog post. Usually about Go, system design or
  security." The user wants **quirky and humble**, never boastful.

## Hosting and ops
- Repo `ganapathys-ramachandran/blog.ganapathy.xyz` (public), GitHub Pages via Actions, push to `main`
  deploys. Custom domain `blog.ganapathy.xyz`, HTTPS enforced. DNS: GoDaddy CNAME `blog` to
  `ganapathys-ramachandran.github.io` (use the `godaddy-dns` skill).
- Gotcha: removing/re-adding the Pages custom domain (used to kick certificate issuance) can leave a
  cached "Site not found" 404 on GitHub's CDN for compressed requests. Fix: `gh workflow run pages.yml`.
  Verify with `curl -H 'Accept-Encoding: gzip, br'`.
- Commits use the GitHub no-reply email (repo-local `user.email`).

## Open items
- User must install the giscus GitHub App on this repo for comments to work.
- User should remove the custom domain from Blogger (posts remain on blogspot as a backup).
- Old Blogger feed `/feeds/posts/default` and `/search/label/*` links 404; new feed is `/index.xml`.
- Placeholder posts "AI" and "Stay tuned..." could be drafted/removed (ask first).
- Some code examples are split across two blocks, as in the original posts.
