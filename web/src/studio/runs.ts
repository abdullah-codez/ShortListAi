import type { JSONContent } from "@tiptap/core";
import type { Run } from "../api/types.gen";

/** The run colours a user may pick (backend `docmodel/palette.py`; a test keeps them equal). */
export const PALETTE = {
  gray: "#4B5563",
  navy: "#1F3A68",
  blue: "#1D4ED8",
  teal: "#0F766E",
  green: "#15803D",
  maroon: "#9F1239",
  purple: "#6D28D9",
  subtitle: "#666666", // Google Docs' subtitle gray: offered as a text style, not a swatch
} as const;
export type PaletteColor = keyof typeof PALETTE;
/** The colours shown as swatches; "subtitle" has its own button. */
export const SWATCH_COLORS = (Object.keys(PALETTE) as PaletteColor[]).filter(
  (c) => c !== "subtitle",
);

const BY_HEX = new Map<string, PaletteColor>(
  Object.entries(PALETTE).map(([name, hex]) => [hex.toLowerCase(), name as PaletteColor]),
);

const RGB = /^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*1\s*)?\)$/i;

/** The palette name for a CSS colour (`#1f3a68` or the browser's `rgb(31, 58, 104)`), else null. */
export function colorName(css: unknown): PaletteColor | null {
  if (typeof css !== "string") return null;
  let hex = css.trim().toLowerCase();
  const rgb = RGB.exec(hex);
  if (rgb !== null) {
    hex =
      "#" +
      rgb
        .slice(1, 4)
        .map((n) => Number(n).toString(16).padStart(2, "0"))
        .join("");
  }
  return BY_HEX.get(hex) ?? null;
}

/** A run with only the marks that are on: the shape the API gets and the shape we compare. */
export function cleanRun(run: Run): Run {
  const out: Run = { text: run.text };
  if (run.bold === true) out.bold = true;
  if (run.italic === true) out.italic = true;
  if (run.underline === true) out.underline = true;
  if (run.color !== undefined && run.color !== null) out.color = run.color;
  if (run.url !== undefined && run.url !== null && run.url !== "") out.url = run.url;
  return out;
}

function sameMarks(a: Run, b: Run): boolean {
  return (
    a.bold === b.bold &&
    a.italic === b.italic &&
    a.underline === b.underline &&
    a.color === b.color &&
    a.url === b.url
  );
}

/** Clean runs, drop empty ones, and join neighbours that carry the same marks. */
export function mergeRuns(runs: readonly Run[]): Run[] {
  const out: Run[] = [];
  for (const raw of runs) {
    if (raw.text === "") continue;
    const run = cleanRun(raw);
    const last = out.at(-1);
    if (last !== undefined && sameMarks(last, run)) {
      out[out.length - 1] = { ...last, text: last.text + run.text };
    } else {
      out.push(run);
    }
  }
  return out;
}

export function runsEqual(a: readonly Run[], b: readonly Run[]): boolean {
  return JSON.stringify(mergeRuns(a)) === JSON.stringify(mergeRuns(b));
}

/** Runs → a one-paragraph TipTap document. */
export function runsToDoc(runs: readonly Run[]): JSONContent {
  const content: JSONContent[] = mergeRuns(runs).map((run) => {
    const marks: NonNullable<JSONContent["marks"]> = [];
    if (run.bold === true) marks.push({ type: "bold" });
    if (run.italic === true) marks.push({ type: "italic" });
    if (run.underline === true) marks.push({ type: "underline" });
    if (run.url !== undefined && run.url !== null)
      marks.push({ type: "link", attrs: { href: run.url } });
    if (run.color !== undefined && run.color !== null) {
      marks.push({ type: "textStyle", attrs: { color: PALETTE[run.color] } });
    }
    return marks.length > 0
      ? { type: "text", text: run.text, marks }
      : { type: "text", text: run.text };
  });
  return {
    type: "doc",
    content: [content.length > 0 ? { type: "paragraph", content } : { type: "paragraph" }],
  };
}

/** A TipTap document → runs. Several paragraphs (a paste) join with a space: a bullet is one line. */
export function docToRuns(doc: JSONContent): Run[] {
  const runs: Run[] = [];
  (doc.content ?? []).forEach((para, i) => {
    if (i > 0) runs.push({ text: " " });
    for (const node of para.content ?? []) {
      if (node.type !== "text" || node.text === undefined) continue;
      const run: Run = { text: node.text };
      for (const mark of node.marks ?? []) {
        if (mark.type === "bold") run.bold = true;
        else if (mark.type === "italic") run.italic = true;
        else if (mark.type === "underline") run.underline = true;
        else if (mark.type === "link" && typeof mark.attrs?.href === "string")
          run.url = mark.attrs.href;
        else if (mark.type === "textStyle") {
          const color = colorName(mark.attrs?.color);
          if (color !== null) run.color = color;
        }
      }
      runs.push(run);
    }
  });
  const merged = mergeRuns(runs);
  // Trim the line's ends, as the plain editor did.
  const first = merged[0];
  if (first !== undefined) merged[0] = { ...first, text: first.text.trimStart() };
  const last = merged.at(-1);
  if (last !== undefined) merged[merged.length - 1] = { ...last, text: last.text.trimEnd() };
  return mergeRuns(merged);
}

const SCHEME = /^([A-Za-z][A-Za-z0-9+.-]*):/;
const HOST_PORT = /^[^/:]+\.[^/:]+:\d+(?:[/?#]|$)/;
const ALLOWED = new Set(["http", "https", "mailto", "tel"]);

/** Why `url` can't be a link, or null when it can (backend `docmodel/links.py`, `link_scheme`). */
export function linkProblem(url: string): string | null {
  const raw = url.trim();
  if (raw === "") return "A link needs an address.";
  const match = SCHEME.exec(raw);
  if (match !== null && !HOST_PORT.test(raw)) {
    const scheme = (match[1] ?? "").toLowerCase();
    if (!ALLOWED.has(scheme)) return `Links must be web, email or phone links, not ${scheme}:`;
    if (raw.slice(match[0].length).replace(/^[/ ]+|[/ ]+$/g, "") === "") {
      return "A link needs an address.";
    }
  }
  return null;
}
