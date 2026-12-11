import type { AtsMatch } from "../api/http";

/** A job keyword found on a page, in PDF points from the page's top-left (the layout map's frame). */
export interface KeywordSpot {
  term: string;
  requirement: string;
  /** The tailored version shows it and the original didn't. */
  added: boolean;
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

export interface Keyword {
  term: string;
  requirement: string;
  added: boolean;
}

/** The terms to highlight: every JD term the tailored version shows verbatim. */
export function keywordsOf(match: AtsMatch): Keyword[] {
  const before = new Set(
    match.before.keywords.flatMap((k) => k.matched.map((t) => t.toLowerCase())),
  );
  const out: Keyword[] = [];
  const seen = new Set<string>();
  for (const hit of match.after?.keywords ?? []) {
    for (const term of hit.matched) {
      const key = term.toLowerCase();
      if (seen.has(key)) continue;
      seen.add(key);
      out.push({ term, requirement: hit.requirement, added: !before.has(key) });
    }
  }
  return out;
}

const escape = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** The backend's match rule (tailor/jd.py `in_text`): case-insensitive, symbol-aware boundaries. */
export function termPattern(term: string): RegExp {
  const cleaned = term.split(/\s+/).filter(Boolean).join(" ");
  return new RegExp(`(?<![\\w+#])${escape(cleaned).replace(/ /g, "\\s+")}(?![\\w+#])`, "gi");
}

interface TextItemLike {
  str: string;
  transform: number[];
  width: number;
  height: number;
}

const isTextItem = (item: unknown): item is TextItemLike =>
  typeof item === "object" &&
  item !== null &&
  typeof (item as TextItemLike).str === "string" &&
  Array.isArray((item as TextItemLike).transform) &&
  typeof (item as TextItemLike).width === "number";

/**
 * Where each keyword sits on a page, from pdf.js `getTextContent().items` (a run of text with its
 * baseline origin in `transform[4..5]`, from the bottom-left). A match's horizontal extent is its
 * share of the run's width, which is close enough for a highlight. A term split across two runs
 * isn't found.
 */
export function keywordSpots(
  items: readonly unknown[],
  pageHeight: number,
  keywords: readonly Keyword[],
): KeywordSpot[] {
  const out: KeywordSpot[] = [];
  const patterns = keywords.map((k) => ({ ...k, pattern: termPattern(k.term) }));
  for (const item of items) {
    if (!isTextItem(item) || item.str.length === 0) continue;
    const x = item.transform[4] ?? 0;
    const baseline = item.transform[5] ?? 0;
    const size = item.height || Math.abs(item.transform[3] ?? 0) || 10;
    const perChar = item.width / item.str.length;
    for (const k of patterns) {
      k.pattern.lastIndex = 0;
      for (let m = k.pattern.exec(item.str); m !== null; m = k.pattern.exec(item.str)) {
        out.push({
          term: k.term,
          requirement: k.requirement,
          added: k.added,
          x0: x + perChar * m.index,
          x1: x + perChar * (m.index + m[0].length),
          y0: pageHeight - baseline - size * 0.85,
          y1: pageHeight - baseline + size * 0.2,
        });
      }
    }
  }
  return out;
}
