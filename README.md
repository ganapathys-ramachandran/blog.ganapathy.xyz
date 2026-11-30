# blog.ganapathy.xyz

Source for **Programmer's Insight**, migrated from Blogger to [Hugo](https://gohugo.io).
Custom theme in `layouts/` + `assets/css/`: no JavaScript, no third-party requests, strict CSP.

```
content/posts/   # posts: imported Blogger posts are .html, new posts are .md
layouts/         # templates (home, page, list, partials)
assets/css/      # styles (main.css + generated syntax.css)
tools/           # import_blogger.py (one-off Blogger import)
tests/           # stdlib unittest checks
```

## Write a new post

```bash
hugo new content posts/my-new-post.md   # creates a draft
hugo server --buildDrafts               # preview at http://localhost:1313
```

Set `draft = false` when ready. New posts get URLs like `/2026/12/my-new-post.html`.

Every post belongs to exactly one section (set `categories` in front matter; tests enforce it):

| Section | URL | For |
|---|---|---|
| Stack traces | `/stack-traces/` | thoughts, opinions, gotchas |
| Learnings | `/learnings/` | concepts and guides |
| Experiments | `/experiments/` | things I built or tried |

## Ko-fi

Set `params.kofi` in `hugo.toml` to your Ko-fi username to show a "Support on Ko-fi" button
in the header, on the home page and at the end of every post. It is a plain link: no Ko-fi
script or widget is loaded.

## Build and test

```bash
hugo --gc --minify
python3 -m unittest discover tests
```

Tests check the importer's sanitizer, that every old Blogger URL (`/yyyy/mm/slug.html`) is still
built, that posts contain no unsafe markup, and that every page has a CSP and no scripts.

## Re-import from Blogger

```bash
curl -s 'https://blog.ganapathy.xyz/feeds/posts/default?alt=json&max-results=500' -o /tmp/posts.json
python3 tools/import_blogger.py /tmp/posts.json content/posts          # skips existing files
python3 tools/import_blogger.py --force /tmp/posts.json content/posts  # overwrite
```

Only works while DNS still points at Blogger (or use the `*.blogspot.com` address).

## Deploy

Pushing to `main` builds with a pinned, checksum-verified Hugo, runs the tests, and publishes
`public/` to GitHub Pages (`.github/workflows/pages.yml`). Custom domain: `blog.ganapathy.xyz`.
