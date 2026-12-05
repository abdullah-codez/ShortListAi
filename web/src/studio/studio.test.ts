import { describe, expect, it } from "vitest";
import { EMPTY_HISTORY, afterEdit, redo, undo } from "./history";
import { acceptPreview, acceptVersion, type Preview } from "./stale";
import { nodeAt } from "./hit";
import { asText, moveTarget } from "./tree";

const preview = (version: number): Preview => ({
  version,
  pdfUrl: `/v${String(version)}.pdf`,
  layout: null,
});

describe("stale compile guard", () => {
  it("never lets an older compile overwrite a newer preview", () => {
    const newer = preview(7);
    expect(acceptPreview(newer, preview(6))).toBe(newer);
    expect(acceptPreview(newer, preview(5))).toBe(newer);
  });

  it("moves forward when a newer (or the same) version arrives", () => {
    const older = preview(3);
    expect(acceptPreview(older, preview(4)).version).toBe(4);
    expect(acceptPreview(older, preview(3)).version).toBe(3);
    expect(acceptPreview(null, older)).toBe(older);
  });

  it("holds for any order of arrival", () => {
    const arrivals = [4, 2, 5, 3, 1, 5];
    let shown: Preview | null = null;
    for (const v of arrivals) {
      shown = acceptPreview(shown, preview(v));
      expect(shown.version).toBe(Math.max(...arrivals.slice(0, arrivals.indexOf(v) + 1)));
    }
    expect(acceptVersion({ version: 5 }, { version: 2 })).toEqual({ version: 5 });
  });
});

describe("undo and redo", () => {
  it("walks versions back and forward, and a new edit clears redo", () => {
    let h = afterEdit(EMPTY_HISTORY, 0); // edited while on v0, now on v1
    h = afterEdit(h, 1); // edited on v1, now on v2
    const back = undo(h, 2);
    expect(back?.target).toBe(1);
    const forward = back && redo(back.next, 1);
    expect(forward?.target).toBe(2);
    const edited = back && afterEdit(back.next, 3);
    expect(edited?.future).toEqual([]);
    expect(undo(EMPTY_HISTORY, 0)).toBeNull();
    expect(redo(EMPTY_HISTORY, 0)).toBeNull();
  });
});

describe("drag target", () => {
  const ids = ["a", "b", "c", "d"];
  it("puts a dragged-down item after the target", () => {
    expect(moveTarget(ids, "a", "c")).toEqual({ after_id: "c" });
  });
  it("puts a dragged-up item before the target", () => {
    expect(moveTarget(ids, "d", "b")).toEqual({ after_id: "a" });
    expect(moveTarget(ids, "c", "a")).toEqual({ after_id: null });
  });
  it("ignores a drop on itself or on a stranger", () => {
    expect(moveTarget(ids, "a", "a")).toBeNull();
    expect(moveTarget(ids, "a", "z")).toBeNull();
  });
});

describe("click to select", () => {
  const box = (p: number, x0: number, y0: number, x1: number, y1: number) => ({
    p,
    x0,
    y0,
    x1,
    y1,
  });
  const nodes = {
    entry: [box(0, 10, 10, 200, 100)],
    bullet: [box(0, 20, 40, 190, 60)],
    other: [box(1, 10, 10, 200, 100)],
  };
  it("picks the smallest box under the point on that page", () => {
    expect(nodeAt(nodes, 0, 50, 50)).toBe("bullet");
    expect(nodeAt(nodes, 0, 50, 20)).toBe("entry");
    expect(nodeAt(nodes, 1, 50, 50)).toBe("other");
    expect(nodeAt(nodes, 0, 500, 500)).toBeNull();
  });
});

describe("change text", () => {
  it("shows a skills row as its items, never as JSON", () => {
    expect(asText({ items: ["FastAPI", "Kubernetes"], origin: "upload" })).toBe(
      "FastAPI, Kubernetes",
    );
    expect(asText({ text: "Built an API" })).toBe("Built an API");
    expect(
      asText({
        runs: [
          { text: "Built ", bold: false },
          { text: "an API", bold: true, url: null },
        ],
        origin: "upload",
        evidence: [],
      }),
    ).toBe("Built an API");
    expect(asText("plain")).toBe("plain");
  });
});
