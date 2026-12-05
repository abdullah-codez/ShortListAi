import { describe, expect, it } from "vitest";
import { fieldCss, nextTri, withStyle } from "./fieldStyle";

describe("field styles", () => {
  it("cycles bold and italic: template, on, off, template", () => {
    expect(nextTri(undefined)).toBe(true);
    expect(nextTri(null)).toBe(true);
    expect(nextTri(true)).toBe(false);
    expect(nextTri(false)).toBe(null);
  });

  it("drops defaults, so a fully reset style is {}", () => {
    expect(withStyle({ bold: true, color: "navy" }, { bold: null, color: null })).toEqual({});
    expect(withStyle(undefined, { underline: false })).toEqual({});
    expect(withStyle({ italic: false }, { color: "subtitle" })).toEqual({
      italic: false,
      color: "subtitle",
    });
  });

  it("shows a style as css, Subtitle as light gray", () => {
    expect(fieldCss(undefined)).toEqual({});
    expect(fieldCss({ bold: false, italic: true, underline: true, color: "subtitle" })).toEqual({
      fontWeight: 400,
      fontStyle: "italic",
      textDecorationLine: "underline",
      color: "#666666",
    });
  });
});
