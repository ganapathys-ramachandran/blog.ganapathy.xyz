// Client-side search over the static Pagefind index (built in CI by `pagefind --site public`).
// Everything runs in the browser against files on this site: no search service, no tracking.

const input = document.getElementById("search-input");
const status = document.getElementById("search-status");
const list = document.getElementById("search-results");

let pagefind;
async function load() {
  if (!pagefind) {
    pagefind = await import("/pagefind/pagefind.js");
    await pagefind.options({ excerptLength: 24 });
    pagefind.init();
  }
  return pagefind;
}

function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined) n.textContent = text;
  return n;
}

// Pagefind excerpts contain only text plus <mark> highlights. Rebuild them safely
// (no innerHTML): split on the marks and create text nodes / <mark> elements.
function excerptNode(excerpt) {
  const p = el("p", "result-excerpt");
  const parts = excerpt.split(/<mark>|<\/mark>/);
  parts.forEach((part, i) => {
    const text = part.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, "&");
    p.append(i % 2 ? el("mark", null, text) : document.createTextNode(text));
  });
  return p;
}

let seq = 0;
async function run(query) {
  const mine = ++seq;
  const q = query.trim();
  const url = new URL(window.location.href);
  if (q) url.searchParams.set("q", q); else url.searchParams.delete("q");
  history.replaceState(null, "", url);

  if (!q) { list.replaceChildren(); status.textContent = ""; return; }
  status.textContent = "Searching…";
  let pf;
  try {
    pf = await load();
  } catch {
    status.textContent = "Search isn't available in this preview. It works on the published site.";
    return;
  }
  const res = await pf.debouncedSearch(q, {}, 200);
  if (res === null || mine !== seq) return; // superseded by a newer keystroke
  const data = await Promise.all(res.results.slice(0, 20).map((r) => r.data()));
  if (mine !== seq) return;

  status.textContent = `${res.results.length} result${res.results.length === 1 ? "" : "s"} for “${q}”`;
  list.replaceChildren(...data.map((d) => {
    const li = el("li");
    if (d.meta.section) li.append(el("span", `section-label section-${d.meta.sectionslug || ""}`, d.meta.section));
    const a = el("a", "result-title", d.meta.title || d.url);
    a.href = d.url;
    li.append(a, excerptNode(d.excerpt));
    return li;
  }));
}

input.addEventListener("input", () => run(input.value));
const initial = new URL(window.location.href).searchParams.get("q");
if (initial) { input.value = initial; run(initial); }
input.focus();
