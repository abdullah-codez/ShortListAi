import { describe, expect, it } from "vitest";
import type { AtsMatch, AtsScore, KeywordHit } from "../api/http";
import { keywordSpots, keywordsOf, termPattern } from "./keywords";

const hit = (id: string, matched: string[], found: KeywordHit["found"] = "exact"): KeywordHit => ({
  requirement_id: id,
  requirement: `Requirement ${id}`,
  priority: "must",
  terms: matched.length > 0 ? matched : ["Rust"],
  found,
  matched,
});

const score = (keywords: KeywordHit[]): AtsScore => ({
  score: 0,
  keyword_score: 0,
  parse_score: 100,
  must_found: 0,
  must_total: 0,
  nice_found: 0,
  nice_total: 0,
  unscored: 0,
  keywords,
  sections: {},
  contact: {},
});

const match: AtsMatch = {
  before: score([hit("q_1", ["Python"]), hit("q_2", [], "missing")]),
  after: score([hit("q_1", ["Python"]), hit("q_2", ["Kubernetes"])]),
};

describe("keyword highlights", () => {
  it("lists the tailored version's terms and marks the ones tailoring added", () => {
    expect(keywordsOf(match)).toEqual([
      { term: "Python", requirement: "Requirement q_1", added: false },
      { term: "Kubernetes", requirement: "Requirement q_2", added: true },
    ]);
    expect(keywordsOf({ before: match.before })).toEqual([]);
  });

  it("matches like the backend: any case, whole tokens, symbols kept", () => {
    expect(termPattern("Go").test("Worked at Google")).toBe(false);
    expect(termPattern("C++").test("Wrote c++ and Go")).toBe(true);
    expect(termPattern("machine learning").test("Machine  Learning models")).toBe(true);
  });

  it("places a match by its share of the text run, in top-left page points", () => {
    const items = [
      { str: "Ran Kubernetes", transform: [10, 0, 0, 10, 100, 700], width: 140, height: 10 },
    ];
    const [spot] = keywordSpots(items, 792, keywordsOf(match));
    expect(spot).toMatchObject({ term: "Kubernetes", added: true });
    expect(spot?.x0).toBeCloseTo(140);
    expect(spot?.x1).toBeCloseTo(240);
    expect(spot?.y0).toBeCloseTo(792 - 700 - 8.5);
    expect(spot?.y1).toBeCloseTo(792 - 700 + 2);
  });

  it("ignores items that aren't text runs and finds every occurrence", () => {
    const items = [
      { type: "beginMarkedContent" },
      { str: "Python, python", transform: [1, 0, 0, 1, 0, 0], width: 140, height: 10 },
    ];
    expect(keywordSpots(items, 100, keywordsOf(match))).toHaveLength(2);
  });
});

describe("keywordSpots widths", () => {
  it("places a match by measured text width, not an average character", () => {
    // "ii" is narrow, "MM" wide: with real widths the box for "MM" starts after the narrow part.
    const widths: Record<string, number> = { i: 1, M: 4 };
    const measure = (t: string) => Array.from(t).reduce((n, ch) => n + (widths[ch] ?? 2), 0);
    const item = { str: "iiii MM", transform: [1, 0, 0, 10, 100, 700], width: 14, height: 10 };
    const [spot] = keywordSpots(
      [item],
      800,
      [{ term: "MM", requirement: "r", added: false }],
      measure,
    );
    expect(spot?.x0).toBeCloseTo(106); // "iiii " = 4 + 2 = 6 of 14
    expect(spot?.x1).toBeCloseTo(114);
  });
});
