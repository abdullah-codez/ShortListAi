import { describe, expect, it } from "vitest";
import type { AtsScore } from "../api/http";
import type { Node } from "../api/types.gen";
import { rescore, roundHalfEven, visibleText } from "./liveScore";

const doc = (headline: string, skills: string[], hiddenSkills = false): Node => ({
  id: "doc",
  kind: "document",
  children: [
    {
      id: "header",
      kind: "header",
      fields: { name: "Sam Example" },
      children: [{ id: "c0", kind: "contact", fields: { type: "text", text: headline } }],
    },
    {
      id: "s1",
      kind: "section",
      fields: { title: "Skills" },
      hidden: hiddenSkills,
      children: [{ id: "r1", kind: "skills_row", fields: { label: "Tools" }, items: skills }],
    },
  ],
});

const after: AtsScore = {
  score: 0,
  keyword_score: 0,
  parse_score: 100,
  must_found: 0,
  must_total: 1,
  nice_found: 0,
  nice_total: 1,
  unscored: 0,
  sections: {},
  contact: {},
  title: "AI Engineer",
  title_found: false,
  keywords: [
    {
      requirement_id: "q_1",
      requirement: "Docker",
      priority: "must",
      terms: ["Docker"],
      found: "missing",
      matched: [],
    },
    {
      requirement_id: "q_2",
      requirement: "AWS",
      priority: "nice",
      terms: ["AWS"],
      found: "equivalent",
      matched: [],
    },
  ],
};

describe("rescore", () => {
  it("rounds halves like Python", () => {
    expect([
      roundHalfEven(12.5),
      roundHalfEven(13.5),
      roundHalfEven(87.5),
      roundHalfEven(4.4),
    ]).toEqual([12, 14, 88, 4]);
  });

  it("matches the backend's formula and moves with the user's edits", () => {
    // must missing (0/3) + nice equivalent (0.5/1) -> keyword 12.5 -> 12 (as Python rounds);
    // 0.7*12 + 0 + 20 = 28
    expect(rescore(after, doc("Data Analyst", [])).score).toBe(28);
    // the user sets the title and adds Docker: keyword 3.5/4 = 87.5 -> 88; 0.7*88 + 10 + 20 = 92
    const now = rescore(after, doc("Junior AI Engineer", ["Docker"]));
    expect([now.score, now.must_found, now.title_found]).toEqual([92, 1, true]);
  });

  it("leaves hidden nodes out", () => {
    expect(visibleText(doc("x", ["Docker"], true))).not.toContain("Docker");
  });
});
