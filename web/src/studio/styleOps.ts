import type { StudioOp } from "../api/http";
import type { StyleSpec } from "../api/types.gen";
import { PALETTE } from "./runs";

export type LinkStyle = "plain" | "underline" | "colored";

/** Coloured links in black would look plain, so choosing them also picks the palette blue. */
export function linkStyleOp(next: LinkStyle, style: StyleSpec): StudioOp {
  const black = (style.colors?.link ?? "#000000").toLowerCase() === "#000000";
  return {
    op: "set_style",
    style:
      next === "colored" && black
        ? { links: { style: next }, colors: { link: PALETTE.blue } }
        : { links: { style: next } },
  };
}

/** Black plus the run palette: the colours the style panel offers for headings and body text. */
export const STYLE_COLORS: readonly (readonly [string, string])[] = [
  ["black", "#000000"],
  ...Object.entries(PALETTE).filter(([name]) => name !== "subtitle"),
];

/** A heading colour also colours its rule, so the two never clash. */
export function colorOp(target: "heading" | "text", hex: string): StudioOp {
  return {
    op: "set_style",
    style: { colors: target === "heading" ? { heading: hex, rule: hex } : { text: hex } },
  };
}
