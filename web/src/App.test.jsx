import React from "react";
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import App, { parseRoute } from "./App.jsx";
import { fixture } from "./test/fixture.js";
import { renderMarkdown, slugify, wikiPages } from "./views/Wiki.jsx";

window.scrollTo = () => {}; // jsdom does not implement scrolling

afterEach(() => { cleanup(); window.location.hash = ""; try { window.localStorage?.clear?.(); } catch { /* no storage */ } });

describe("routes", () => {
  it("parses views, wiki pages and anchors", () => {
    expect(parseRoute("")).toEqual({ view: "overview", page: null, anchor: null });
    expect(parseRoute("#/timeline")).toMatchObject({ view: "timeline" });
    expect(parseRoute("#/wiki")).toEqual({ view: "wiki", page: "index", anchor: null });
    expect(parseRoute("#/wiki/glossary/presence")).toEqual({ view: "wiki", page: "glossary", anchor: "presence" });
    expect(parseRoute("#/nonsense")).toMatchObject({ view: "overview" });
  });
});

describe("wiki", () => {
  it("rewrites wiki links to app routes and gives headings ids", () => {
    const html = renderMarkdown("# Title\n\n## Clip mean\n\nSee [presence](glossary.md#presence), [basics](basics.md), [here](#clip-mean) and [web](https://example.org).");
    expect(html).toContain('<h2 id="clip-mean">Clip mean</h2>');
    expect(html).toContain('href="#/wiki/glossary/presence"');
    expect(html).toContain('href="#/wiki/basics"');
    expect(html).toContain('data-anchor="clip-mean"');
    expect(html).toContain('target="_blank"');
    expect(slugify("Presence gate")).toBe("presence-gate");
  });
  it("orders the real pages and every page has a title and only links to pages that exist", () => {
    const pages = wikiPages();
    expect(pages[0].name).toBe("index");
    const names = new Set(pages.map((p) => p.name));
    for (const page of pages) {
      expect(page.title.length).toBeGreaterThan(2);
      for (const [, target] of page.text.matchAll(/\]\(([a-z0-9-]+)\.md(?:#[a-z0-9-]+)?\)/g)) expect(names.has(target), `${page.name} -> ${target}`).toBe(true);
    }
  });
  it("glossary anchors used by the explorer help exist", async () => {
    const { INFO } = await import("./lib/info.js");
    const glossary = wikiPages().find((p) => p.name === "glossary");
    const ids = new Set([...renderMarkdown(glossary.text).matchAll(/id="([^"]+)"/g)].map((m) => m[1]));
    for (const [key, info] of Object.entries(INFO)) expect(ids.has(info.glossary), `${key} -> ${info.glossary}`).toBe(true);
  });
});

describe("app", () => {
  it("renders the overview, timeline and compare views from data", () => {
    render(<App initialData={fixture} fetchData={false} />);
    expect(screen.getByText("Analysis: warnings, hints and suggestions")).toBeTruthy();
    expect(screen.getByText("Absent targets are always filled in")).toBeTruthy();
    window.location.hash = "#/timeline";
    fireEvent(window, new HashChangeEvent("hashchange"));
    expect(screen.getByLabelText("Song")).toBeTruthy();
    expect(screen.getAllByText("singing voice 20s/2s").length).toBeGreaterThan(0);
    window.location.hash = "#/compare";
    fireEvent(window, new HashChangeEvent("hashchange"));
    expect(screen.getByText(/No pinned segments yet/)).toBeTruthy();
  });
  it("shows how to build the data when it is missing and keeps the wiki available", () => {
    render(<App initialData={null} fetchData={false} />);
    expect(screen.getByText("Loading explorer data")).toBeTruthy();
    window.location.hash = "#/wiki/glossary";
    fireEvent(window, new HashChangeEvent("hashchange"));
    expect(screen.getByRole("navigation", { name: "Wiki pages" })).toBeTruthy();
  });
});
