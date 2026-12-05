import { describe, expect, it } from "vitest";
import type { Run } from "../api/types.gen";
// The backend's palette table, as text (a test keeps the two copies equal).
import palettePy from "../../../backend/src/shortlist/docmodel/palette.py?raw";
import {
  PALETTE,
  colorName,
  docToRuns,
  linkProblem,
  mergeRuns,
  runsEqual,
  runsToDoc,
} from "./runs";

const formatted: Run[] = [
  { text: "Built " },
  { text: "a REST API", bold: true },
  { text: " with " },
  { text: "FastAPI", italic: true, url: "https://fastapi.tiangolo.com" },
  { text: " for " },
  { text: "40 teams", underline: true, color: "navy" },
];

describe("runs ↔ editor", () => {
  it("round-trips every mark", () => {
    expect(docToRuns(runsToDoc(formatted))).toEqual(formatted);
  });

  it("drops false marks and empty runs, and joins neighbours with the same marks", () => {
    expect(
      mergeRuns([
        { text: "Cut ", bold: false, italic: false, url: null, color: null },
        { text: "" },
        { text: "p95 ", bold: true },
        { text: "latency", bold: true },
      ]),
    ).toEqual([{ text: "Cut " }, { text: "p95 latency", bold: true }]);
  });

  it("treats a save that changes nothing as no change", () => {
    const fromServer: Run[] = [
      { text: "Built ", bold: false, italic: false, underline: false, color: null, url: null },
      { text: "an API", bold: true, italic: false, underline: false, color: null, url: null },
    ];
    expect(runsEqual(docToRuns(runsToDoc(fromServer)), fromServer)).toBe(true);
    expect(runsEqual([{ text: "Built an API" }], fromServer)).toBe(false);
  });

  it("joins pasted paragraphs into one line and trims its ends", () => {
    const doc = {
      type: "doc",
      content: [
        { type: "paragraph", content: [{ type: "text", text: "  First" }] },
        { type: "paragraph", content: [{ type: "text", text: "second  " }] },
      ],
    };
    expect(docToRuns(doc)).toEqual([{ text: "First second" }]);
  });

  it("keeps only palette colours", () => {
    const doc = {
      type: "doc",
      content: [
        {
          type: "paragraph",
          content: [
            {
              type: "text",
              text: "a",
              marks: [{ type: "textStyle", attrs: { color: "#ff0000" } }],
            },
            {
              type: "text",
              text: "b",
              marks: [{ type: "textStyle", attrs: { color: "#0f766e" } }],
            },
          ],
        },
      ],
    };
    expect(docToRuns(doc)).toEqual([{ text: "a" }, { text: "b", color: "teal" }]);
  });

  it("reads a palette colour as hex or as the browser's rgb()", () => {
    expect(colorName("#1F3A68")).toBe("navy");
    expect(colorName("rgb(31, 58, 104)")).toBe("navy");
    expect(colorName("rgb(255, 0, 0)")).toBeNull();
    expect(colorName(null)).toBeNull();
  });

  it("matches the backend palette", () => {
    const found = Object.fromEntries(
      [...palettePy.matchAll(/"(\w+)": "(#[0-9A-Fa-f]{6})"/g)].map((m): [string, string] => [
        m[1] ?? "",
        m[2] ?? "",
      ]),
    );
    expect(found).toEqual(PALETTE);
  });
});

describe("linkProblem", () => {
  it.each([
    "https://example.com",
    "http://example.com/a?b=c",
    "mailto:a@b.co",
    "tel:+1 555 0100",
    "example.com",
    "example.com:8080/x",
    "a@b.co",
    "HTTPS://EXAMPLE.COM",
  ])("allows %s", (url) => {
    expect(linkProblem(url)).toBeNull();
  });

  it.each([
    "javascript:alert(1)",
    "file:///etc/passwd",
    "data:text/html,x",
    "ftp://x.org",
    "https://",
    "mailto:",
    "",
    "  ",
  ])("refuses %s", (url) => {
    expect(linkProblem(url)).not.toBeNull();
  });
});
