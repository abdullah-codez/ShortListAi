// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { AtsScore } from "../api/http";
import { AtsMeter } from "./AtsMeter";

const score = (value: number, matched: string[]): AtsScore => ({
  score: value,
  keyword_score: value,
  parse_score: 100,
  must_found: matched.length,
  must_total: 2,
  nice_found: 0,
  nice_total: 0,
  unscored: 0,
  keywords: [
    {
      requirement_id: "q_1",
      requirement: "Kubernetes",
      priority: "must",
      terms: ["Kubernetes"],
      found: matched.length > 0 ? "exact" : "missing",
      matched,
    },
  ],
  sections: {},
  contact: {},
});

afterEach(cleanup);

describe("AtsMeter", () => {
  it("shows the original's score while tailoring runs", () => {
    render(<AtsMeter match={{ before: score(42, []) }} compact />);
    expect(screen.getByLabelText("Now: 42 out of 100")).toBeTruthy();
    expect(screen.queryByText(/After/)).toBeNull();
  });

  it("shows before and after with the change, and which keywords tailoring added", () => {
    render(<AtsMeter match={{ before: score(42, []), after: score(71, ["Kubernetes"]) }} />);
    expect(screen.getByLabelText("Before: 42 out of 100")).toBeTruthy();
    expect(screen.getByLabelText("After: 71 out of 100")).toBeTruthy();
    expect(screen.getByText("+29")).toBeTruthy();
    expect(screen.getByText("added")).toBeTruthy();
  });

  it("says so when tailoring lowered the score", () => {
    render(<AtsMeter match={{ before: score(60, []), after: score(55, []) }} />);
    expect(screen.getByText("-5")).toBeTruthy();
  });
});

describe("AtsMeter job title", () => {
  it("says whether the posting's title is on the page", () => {
    const before = { ...score(40, []), title: "AI Engineer", title_found: false };
    const after = { ...score(50, ["Python"]), title: "AI Engineer", title_found: true };
    render(<AtsMeter match={{ before, after }} />);
    expect(screen.getByText(/Job title “AI Engineer” on the page/)).toBeTruthy();
  });
});
