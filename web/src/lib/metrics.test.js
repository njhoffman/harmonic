import { describe, expect, it } from "vitest";
import { fixture } from "../test/fixture.js";
import { allLanes, lanesFor } from "./lanes.js";
import { balancedAccuracy, clipMean, composite, fmtTime, laneStats, leakage, meanDb, median, outcome, quantile, seams } from "./metrics.js";
import { analysisCards, caseRows, rankingRows, songRows } from "./overview.js";

describe("decisions", () => {
  it("scores against a reference and falls back to accepted/rejected without one", () => {
    expect(outcome(0.5, 0.36, 1)).toBe("ok");
    expect(outcome(0.2, 0.36, 1)).toBe("miss");
    expect(outcome(0.5, 0.36, 0)).toBe("false");
    expect(outcome(0.2, 0.36, 0)).toBe("reject");
    expect(outcome(0.36, 0.36, null)).toBe("acc"); // threshold is inclusive
    expect(outcome(null, 0.36, 1)).toBeNull();
  });
  it("balanced accuracy averages both recalls and needs both classes", () => {
    expect(balancedAccuracy([0.9, 0.1, 0.9, 0.1], [1, 1, 0, 0], 0.5)).toBeCloseTo(0.5);
    expect(balancedAccuracy([0.9, 0.1], [1, 0], 0.5)).toBe(1);
    expect(balancedAccuracy([0.9, 0.8], [1, 1], 0.5)).toBeNull();
  });
});

describe("series", () => {
  it("keeps the clip window inside the series", () => {
    expect(clipMean([1, 0, 0, 0], 2)).toEqual([0.5, 0.5, 0, 0]);
    expect(clipMean([1, 1, 1], 6)).toEqual([1, 1, 1]);
    expect(clipMean(null, 6)).toBeNull();
  });
  it("averages levels as power, not as numbers", () => {
    expect(meanDb([-20, -20])).toBeCloseTo(-20);
    expect(meanDb([0, -90])).toBeCloseTo(-3.01, 1);
    expect(meanDb([])).toBeNull();
  });
  it("median, quantile, leakage, composite and seams", () => {
    expect(median([3, 1, 2])).toBe(2);
    expect(median([4, 1, 3, 2])).toBe(2.5);
    expect(quantile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 0.9)).toBe(9);
    expect(leakage({ a: 0.1, b: -0.2, c: 0.05 })).toBeCloseTo(0.15);
    expect(composite({ gain: 0.9, leak: 0.1, ba: 0.8, fill: 0.6 })).toBeCloseTo((0.9 + 0.9 + 0.8 + 0.4) / 4);
    expect(composite({ gain: 0.9, leak: null, ba: null, fill: null })).toBe(0.9);
    expect(seams(20, 2, 60)).toEqual([[18, 20], [36, 38], [54, 56]]);
    expect(seams(2, 2, 60)).toEqual([]);
    expect(fmtTime(75)).toBe("1:15");
    expect(fmtTime(9)).toBe("9s");
  });
});

describe("lanes", () => {
  const filters = (over = {}) => ({ cases: new Set(["mix", "no-drums"]), contexts: new Set(["10s", "20s", "30s"]),
    prompts: new Set(["vocals_singing", "drums"]), versions: new Set(), ...over });
  it("groups mixes by context and follows the filters", () => {
    const track = fixture.tracks[1];
    const lanes = lanesFor(track, fixture.prompts, filters());
    expect(lanes.map((l) => l.group)).toEqual(["mix @ 10s context", "mix @ 10s context", "mix @ 20s context", "mix @ 20s context", "mix @ 30s context", "no-drums"]);
    expect(lanesFor(track, fixture.prompts, filters({ contexts: new Set(["20s"]), prompts: new Set(["drums"]) })).map((l) => l.id))
      .toEqual(["track|mix|drums", "track|no-drums|drums"]);
    expect(lanesFor(track, fixture.prompts, filters({ cases: new Set() }))).toEqual([]);
  });
  it("builds song lanes with seams, gates and all versions when none are chosen", () => {
    const lanes = lanesFor(fixture.tracks[0], fixture.prompts, filters());
    expect(lanes.map((l) => l.group)).toEqual(["singing voice 20s/2s", "singing voice 30s/4s"]);
    expect(lanes[0].seams).toEqual([[3, 4]]);
    expect(lanes[0].gate).toEqual([1, 1, 0, 0, 1, 1]);
    expect(lanes[0].truth).toBeNull();
    expect(allLanes(fixture.tracks[1], fixture.prompts)).toHaveLength(6);
  });
  it("lane statistics count misses and false alarms in a range", () => {
    const lane = lanesFor(fixture.tracks[1], fixture.prompts, filters({ contexts: new Set(["20s"]), prompts: new Set(["vocals_singing"]) }))[0];
    const all = laneStats(lane, 0.36, 6);
    expect([all.n, all.acc, all.miss, all.fa]).toEqual([6, 4, 0, 1]); // 0.4 at index 5 is absent: false alarm
    const raised = laneStats(lane, 0.75, 6);
    expect([raised.miss, raised.fa]).toEqual([1, 0]);
    expect(laneStats(lane, 0.36, 6, 2, 4).acc).toBe(0);
    expect(all.gain).toBeCloseTo(0.9);
  });
});

describe("overview", () => {
  it("ranks prompt x context rows and versions, aggregates cases, and writes cards", () => {
    const rows = rankingRows(fixture, fixture.thresholds);
    const vocal20 = rows.find((r) => r.prompt === "vocals_singing" && r.ctx === "20s");
    expect(vocal20.gain).toBeCloseTo(0.85);
    expect(vocal20.ba).toBeCloseTo((1 + 2 / 3) / 2);
    const songs = songRows(fixture.tracks[0], fixture.thresholds);
    expect(songs.map((s) => s.bassP90)).toEqual([0.2, 0.05]);
    const cases = caseRows(fixture, fixture.thresholds);
    const noDrums = cases.find((c) => c.c === "no-drums" && c.p === "drums");
    expect([noDrums.pres, noDrums.fa, noDrums.note.level]).toEqual([0, 1, "bad"]);
    const cards = analysisCards(fixture, fixture.thresholds, rows, songs);
    const titles = cards.map((c) => c.title);
    expect(titles).toContain("Absent targets are always filled in");
    expect(titles).toContain("Most consistent full-song version: singing voice 30s/4s");
    expect(titles).toContain("singing voice presence is weak on quiet");
    expect(analysisCards(fixture, { ...fixture.thresholds, drums: 0.3 }, rows, songs).some((c) => c.title.startsWith("Thresholds changed"))).toBe(true);
  });
});
