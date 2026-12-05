import { describe, expect, it } from "vitest";
import type { StyleSpec } from "../api/types.gen";
import { autoTarget, linkSpots } from "./links";
import { STYLE_COLORS, colorOp, linkStyleOp } from "./styleOps";

describe("linkSpots", () => {
  it("turns pdf.js link annotations into top-left boxes", () => {
    const spots = linkSpots(
      [
        { subtype: "Link", url: "https://example.com", rect: [72, 700, 200, 712] },
        { subtype: "Link", url: "mailto:a@b.co", rect: [300, 712, 250, 700] },
      ],
      792,
    );
    expect(spots).toEqual([
      { url: "https://example.com", x0: 72, x1: 200, y0: 80, y1: 92 },
      { url: "mailto:a@b.co", x0: 250, x1: 300, y0: 80, y1: 92 },
    ]);
  });

  it("drops anything that isn't a web, email or phone link", () => {
    expect(
      linkSpots(
        [
          { subtype: "Link", url: "javascript:alert(1)", rect: [0, 0, 1, 1] },
          { subtype: "Link", dest: "page2", rect: [0, 0, 1, 1] },
          { subtype: "Widget", url: "https://x.org", rect: [0, 0, 1, 1] },
          { subtype: "Link", url: "https://x.org", rect: [0, 0, 1] },
          null,
        ],
        792,
      ),
    ).toEqual([]);
  });
});

describe("autoTarget", () => {
  it("follows the adapters' rule for a contact with no url", () => {
    expect(autoTarget("email", "a@b.co")).toBe("mailto:a@b.co");
    expect(autoTarget("link", "github.com/alex")).toBe("github.com/alex");
    expect(autoTarget("phone", "555 0100")).toBeNull();
    expect(autoTarget("email", "  ")).toBeNull();
  });
});

describe("linkStyleOp", () => {
  const style = (link: string) => ({ colors: { link } }) as unknown as StyleSpec;
  it("gives coloured links a visible colour when they'd be black", () => {
    expect(linkStyleOp("colored", style("#000000"))).toEqual({
      op: "set_style",
      style: { links: { style: "colored" }, colors: { link: "#1D4ED8" } },
    });
    expect(linkStyleOp("colored", style("#0055AA"))).toEqual({
      op: "set_style",
      style: { links: { style: "colored" } },
    });
    expect(linkStyleOp("underline", style("#000000"))).toEqual({
      op: "set_style",
      style: { links: { style: "underline" } },
    });
  });
});

describe("colorOp", () => {
  it("colours a heading and its rule together, or the body text", () => {
    expect(colorOp("heading", "#1F3A68")).toEqual({
      op: "set_style",
      style: { colors: { heading: "#1F3A68", rule: "#1F3A68" } },
    });
    expect(colorOp("text", "#000000")).toEqual({
      op: "set_style",
      style: { colors: { text: "#000000" } },
    });
  });

  it("offers black and the run palette", () => {
    expect(STYLE_COLORS.map(([name]) => name)).toEqual([
      "black",
      "gray",
      "navy",
      "blue",
      "teal",
      "green",
      "maroon",
      "purple",
    ]);
  });
});
