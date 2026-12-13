import type { AtsMatch, AtsScore, KeywordHit } from "../api/http";
import type { Node } from "../api/types.gen";
import { termPattern } from "./keywords";
import { runsText } from "./tree";

// The backend's numbers (tailor/ats.py, D-85): keep these in step with it.
const WEIGHT = { must: 3, nice: 1 } as const;
const CREDIT = { exact: 1, equivalent: 0.5, missing: 0 } as const;
const KEYWORD_SHARE = 0.8;
const TITLE_SHARE = 0.1;
const TEXT_FIELDS = ["name", "text", "title", "org", "location", "dates", "subtitle", "label"];

/** The words the page shows, one node per line, hidden nodes left out (docmodel tree_text). */
export function visibleText(root: Node): string {
  const lines: string[] = [];
  const visit = (node: Node) => {
    if (node.hidden === true) return;
    const fields = node.fields ?? {};
    const parts = TEXT_FIELDS.map((f) => fields[f] ?? "").filter((t) => t !== "");
    const runs = runsText(node);
    if (runs !== "") parts.push(runs);
    parts.push(...(node.items ?? []));
    if (typeof node.latex === "string") parts.push(node.latex);
    if (parts.length > 0) lines.push(parts.join(" "));
    for (const child of node.children ?? []) visit(child);
  };
  visit(root);
  return lines.join("\n");
}

/** Python's round(): halves go to the even neighbour (12.5 -> 12), so both sides agree. */
export function roundHalfEven(x: number): number {
  const r = Math.round(x);
  return Math.abs(x % 1) === 0.5 && r % 2 !== 0 ? r - 1 : r;
}

const found = (term: string, text: string) => {
  const p = termPattern(term);
  p.lastIndex = 0;
  return p.test(text);
};

/**
 * The tailored score again, for the document as it is now: the user's own edits in the studio
 * (accepting or rejecting a change, setting the headline to the job's title) move the meter. A term
 * the server found only under another spelling keeps that half credit (the spelling table lives in
 * the backend); sections and contact details keep the server's parse score.
 */
export function rescore(after: AtsScore, root: Node): AtsScore {
  const text = visibleText(root);
  let earned = 0;
  let possible = 0;
  const keywords: KeywordHit[] = after.keywords.map((hit) => {
    const matched = hit.terms.filter((t) => found(t, text));
    const state: KeywordHit["found"] =
      matched.length > 0 ? "exact" : hit.found === "equivalent" ? "equivalent" : "missing";
    earned += CREDIT[state] * WEIGHT[hit.priority];
    possible += WEIGHT[hit.priority];
    return { ...hit, found: state, matched };
  });
  const keyword = possible > 0 ? roundHalfEven((100 * earned) / possible) : null;
  const title = after.title ?? null;
  const titleFound = title === null ? null : found(title, text);
  const parse = after.parse_score;
  let total: number;
  if (keyword === null) total = titleFound === null ? parse : 0.8 * parse + 20 * Number(titleFound);
  else if (titleFound === null) total = KEYWORD_SHARE * keyword + (1 - KEYWORD_SHARE) * parse;
  else
    total =
      (KEYWORD_SHARE - TITLE_SHARE) * keyword +
      100 * TITLE_SHARE * Number(titleFound) +
      (1 - KEYWORD_SHARE) * parse;
  const count = (p: "must" | "nice") => keywords.filter((k) => k.priority === p);
  return {
    ...after,
    score: roundHalfEven(total),
    keyword_score: keyword,
    keywords,
    must_found: count("must").filter((k) => k.found === "exact").length,
    nice_found: count("nice").filter((k) => k.found === "exact").length,
    title_found: titleFound,
  };
}

/** The run's match with `after` scored on the current document. */
export function liveMatch(match: AtsMatch, root: Node): AtsMatch {
  return match.after === undefined ? match : { ...match, after: rescore(match.after, root) };
}
