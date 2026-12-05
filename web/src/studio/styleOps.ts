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
