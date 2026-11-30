// Progressive enhancements. The site works fully without this file.
// Loaded as a module (deferred, strict mode); no third-party code.

// 1) "Copy" button on every code block.
for (const pre of document.querySelectorAll(".content pre")) {
  const code = pre.querySelector("code") ?? pre;
  const button = document.createElement("button");
  button.type = "button";
  button.className = "copy-code";
  button.textContent = "Copy";
  button.setAttribute("aria-label", "Copy code to clipboard");
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(code.innerText.replace(/\n$/, ""));
      button.textContent = "Copied ✓";
    } catch {
      button.textContent = "Press ⌘C";
      const range = document.createRange();
      range.selectNodeContents(code);
      const sel = window.getSelection();
      sel.removeAllRanges();
      sel.addRange(range);
    }
    setTimeout(() => { button.textContent = "Copy"; }, 1800);
  });
  const wrap = document.createElement("div");
  wrap.className = "code-wrap";
  pre.replaceWith(wrap);
  wrap.append(pre, button);
}

// 2) Press "/" anywhere to jump to search.
document.addEventListener("keydown", (e) => {
  if (e.key !== "/" || e.metaKey || e.ctrlKey || e.altKey) return;
  const t = e.target;
  if (t instanceof HTMLElement && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
  const box = document.getElementById("search-input");
  e.preventDefault();
  if (box) box.focus();
  else window.location.assign("/search/");
});

// 3) Visitor total: GoatCounter's public count plus visits carried over from Blogger.
//    Without JavaScript the footer still shows the carried-over number ("40,000+").
const counter = document.querySelector(".visit-count[data-src]");
if (counter) {
  fetch(counter.dataset.src, { credentials: "omit", referrerPolicy: "no-referrer" })
    .then((r) => (r.ok ? r.json() : Promise.reject(r.status)))
    .then((d) => {
      const counted = parseInt(String(d.count ?? "0").replace(/[^0-9]/g, ""), 10) || 0;
      const total = counted + (parseInt(counter.dataset.offset, 10) || 0);
      counter.textContent = total.toLocaleString("en-US");
    })
    .catch(() => { /* keep the server-rendered fallback */ });
}
