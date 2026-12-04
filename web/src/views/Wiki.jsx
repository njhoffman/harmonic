import React, { useEffect, useMemo, useRef } from "react";
import { Marked } from "marked";

// Markdown pages from docs/wiki, bundled at build time. Page order is the WIKI_ORDER list;
// pages not listed follow alphabetically.
const sources = import.meta.glob("../../../docs/wiki/*.md", { query: "?raw", import: "default", eager: true });
export const WIKI_ORDER = ["index", "basics", "separation-science", "accuracy", "difficulties", "improving-accuracy", "explorer-guide", "glossary"];

export const slugify = (text) => text.toLowerCase().replace(/<[^>]+>/g, "").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");

export function wikiPages(raw = sources) {
  const pages = Object.entries(raw).map(([path, text]) => {
    const name = path.split("/").pop().replace(/\.md$/, "");
    const title = (text.match(/^#\s+(.+)$/m) || [null, name])[1].trim();
    return { name, title, text };
  });
  const rank = (n) => { const i = WIKI_ORDER.indexOf(n); return i < 0 ? 100 : i; };
  return pages.sort((a, b) => rank(a.name) - rank(b.name) || a.name.localeCompare(b.name));
}

/** Markdown to HTML with heading ids and wiki links rewritten to app routes (`glossary.md#x` -> `#/wiki/glossary/x`). */
export function renderMarkdown(text) {
  const marked = new Marked({
    renderer: {
      heading({ tokens, depth }) {
        const inner = this.parser.parseInline(tokens);
        return `<h${depth} id="${slugify(inner)}">${inner}</h${depth}>\n`;
      },
      link({ href, title, tokens }) {
        const inner = this.parser.parseInline(tokens);
        let target = href;
        const md = href.match(/^(?:\.\/)?([a-z0-9-]+)\.md(?:#([a-z0-9-]+))?$/);
        if (md) target = `#/wiki/${md[1]}${md[2] ? `/${md[2]}` : ""}`;
        else if (href.startsWith("#")) target = null;
        const external = /^https?:/.test(href);
        return `<a href="${target ?? href}"${title ? ` title="${title}"` : ""}${external ? ' target="_blank" rel="noopener"' : ""}${target === null ? ` data-anchor="${href.slice(1)}"` : ""}>${inner}</a>`;
      },
    },
  });
  return marked.parse(text);
}

export default function Wiki({ page, anchor }) {
  const pages = useMemo(() => wikiPages(), []);
  const current = pages.find((p) => p.name === page) || pages[0];
  const html = useMemo(() => (current ? renderMarkdown(current.text) : ""), [current]);
  const doc = useRef(null);
  useEffect(() => {
    if (!doc.current) return;
    const target = anchor && doc.current.querySelector(`#${CSS.escape(anchor)}`);
    try {
      if (target) target.scrollIntoView({ block: "start" });
      else window.scrollTo(0, 0);
    } catch { /* not available (tests) */ }
    // In-page anchors keep the page route.
    doc.current.querySelectorAll("a[data-anchor]").forEach((a) => { a.href = `#/wiki/${current.name}/${a.dataset.anchor}`; });
  }, [html, anchor, current]);
  if (!current) return <p className="empty">No wiki pages found in docs/wiki.</p>;
  return (
    <div className="wiki">
      <nav aria-label="Wiki pages">{pages.map((p) => (
        <a key={p.name} href={`#/wiki/${p.name}`} aria-current={p.name === current.name ? "page" : undefined}>{p.title}</a>))}</nav>
      <article className="doc" ref={doc} dangerouslySetInnerHTML={{ __html: html }} />
    </div>
  );
}
