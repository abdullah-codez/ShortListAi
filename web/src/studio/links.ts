import { linkProblem } from "./runs";

/** A link on a page, in PDF points from the page's top-left (the layout map's frame). */
export interface LinkSpot {
  url: string;
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

const SAFE = /^(https?:|mailto:|tel:)/i;

/**
 * The page's links from pdf.js annotations (`page.getAnnotations()`). pdf.js gives `rect` as
 * [x1, y1, x2, y2] from the bottom-left; only web, email and phone links are kept.
 */
export function linkSpots(annotations: readonly unknown[], pageHeight: number): LinkSpot[] {
  const out: LinkSpot[] = [];
  for (const a of annotations) {
    if (typeof a !== "object" || a === null) continue;
    const { subtype, url, rect } = a as { subtype?: unknown; url?: unknown; rect?: unknown };
    if (subtype !== "Link" || typeof url !== "string" || !SAFE.test(url)) continue;
    if (!Array.isArray(rect) || rect.length !== 4 || !rect.every((n) => typeof n === "number")) {
      continue;
    }
    const [x1, y1, x2, y2] = rect as [number, number, number, number];
    out.push({
      url,
      x0: Math.min(x1, x2),
      x1: Math.max(x1, x2),
      y0: pageHeight - Math.max(y1, y2),
      y1: pageHeight - Math.min(y1, y2),
    });
  }
  return out;
}

/** Where a contact links when it has no `url` of its own (the adapters' rule), or null. */
export function autoTarget(type: string | undefined, text: string): string | null {
  const t = text.trim();
  if (t === "") return null;
  if (type === "email") return `mailto:${t}`;
  if (type === "link") return linkProblem(t) === null ? t : null;
  return null;
}
