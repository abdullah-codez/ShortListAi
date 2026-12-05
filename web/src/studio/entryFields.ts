import type { StudioOp } from "../api/http";
import type { Node } from "../api/types.gen";

/** The text fields an entry may carry, in outline order, with the names the studio shows. */
export const ENTRY_FIELDS = [
  ["title", "Title"],
  ["subtitle", "Subtitle"],
  ["org", "Organisation"],
  ["dates", "Dates"],
  ["location", "Location"],
  ["url", "Link"],
] as const;

export type EntryField = (typeof ENTRY_FIELDS)[number][0];

export const fieldName = (key: string): string => ENTRY_FIELDS.find(([k]) => k === key)?.[1] ?? key;

/** The fields with text, trimmed; empty ones are left out (a new node never gets a blank). */
export function filled(values: Partial<Record<EntryField, string>>): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [key] of ENTRY_FIELDS) {
    const v = values[key]?.trim() ?? "";
    if (v !== "") out[key] = v;
  }
  return out;
}

/**
 * Ops that fold `node` into the entry above it: its bullets move to the end of `above`'s, each
 * of its fields joins `above`'s same field (or fills it when `above` has none), its items are
 * added, and then `node` is deleted. The user edits the result like any entry.
 */
export function mergeUp(node: Node, above: Node): StudioOp[] {
  const ops: StudioOp[] = [];
  let after = above.children?.at(-1)?.id ?? null;
  for (const child of node.children ?? []) {
    ops.push({ op: "move", node_id: child.id, parent_id: above.id, after_id: after });
    after = child.id;
  }
  const fields: Record<string, string> = {};
  for (const [key] of ENTRY_FIELDS) {
    const mine = node.fields?.[key]?.trim() ?? "";
    if (mine === "") continue;
    const theirs = above.fields?.[key]?.trim() ?? "";
    // a link can't be joined: the one above keeps its own unless it has none
    if (key === "url") {
      if (theirs === "") fields[key] = mine;
      continue;
    }
    fields[key] = theirs === "" ? mine : `${theirs} ${mine}`;
  }
  const items = [...(above.items ?? []), ...(node.items ?? [])];
  const edit: StudioOp = { op: "edit_fields", node_id: above.id, fields };
  if ((node.items ?? []).length > 0) edit.items = items;
  if (Object.keys(fields).length > 0 || edit.items !== undefined) ops.push(edit);
  ops.push({ op: "delete", node_id: node.id });
  return ops;
}
