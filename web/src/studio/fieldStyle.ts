import type { CSSProperties } from "react";
import type { FieldStyle } from "../api/types.gen";
import { PALETTE } from "./runs";

/** Bold and italic have three states: the template's look (null), on, and off. */
export function nextTri(value: boolean | null | undefined): boolean | null {
  if (value === null || value === undefined) return true;
  return value ? false : null;
}

/** A field style with `patch` applied and defaults dropped; `{}` means "as the template". */
export function withStyle(style: FieldStyle | undefined, patch: Partial<FieldStyle>): FieldStyle {
  const merged: FieldStyle = { ...(style ?? {}), ...patch };
  const out: FieldStyle = {};
  if (merged.bold !== null && merged.bold !== undefined) out.bold = merged.bold;
  if (merged.italic !== null && merged.italic !== undefined) out.italic = merged.italic;
  if (merged.underline === true) out.underline = true;
  if (merged.color !== null && merged.color !== undefined) out.color = merged.color;
  return out;
}

/** How the outline shows a styled field (null keeps the outline's own look). */
export function fieldCss(style: FieldStyle | undefined): CSSProperties {
  const css: CSSProperties = {};
  if (style === undefined) return css;
  if (style.bold === true) css.fontWeight = 700;
  if (style.bold === false) css.fontWeight = 400;
  if (style.italic === true) css.fontStyle = "italic";
  if (style.italic === false) css.fontStyle = "normal";
  if (style.underline === true) css.textDecorationLine = "underline";
  if (style.color !== null && style.color !== undefined) css.color = PALETTE[style.color];
  return css;
}
