import type { Node } from "../api/types.gen";

export function runsText(node: Node): string {
  return (node.runs ?? []).map((r) => r.text).join("");
}

export function walk(
  node: Node,
  visit: (node: Node, parent: Node | null) => void,
  parent: Node | null = null,
): void {
  visit(node, parent);
  for (const child of node.children ?? []) walk(child, visit, node);
}

export function indexNodes(root: Node): Map<string, { node: Node; parent: Node | null }> {
  const map = new Map<string, { node: Node; parent: Node | null }>();
  walk(root, (node, parent) => {
    map.set(node.id, { node, parent });
  });
  return map;
}

/** `move` op for dragging `activeId` onto `overId`'s place among `siblings` (ids in order). */
export function moveTarget(
  siblings: string[],
  activeId: string,
  overId: string,
): { after_id: string | null } | null {
  const from = siblings.indexOf(activeId);
  const to = siblings.indexOf(overId);
  if (from < 0 || to < 0 || from === to) return null;
  const without = siblings.filter((id) => id !== activeId);
  const at = without.indexOf(overId);
  // Dragging down puts it after the target; dragging up puts it before the target.
  const after = from < to ? at : at - 1;
  return { after_id: after < 0 ? null : (without[after] ?? null) };
}

/** A short label for a node in the outline. */
export function labelOf(node: Node): string {
  const f = node.fields ?? {};
  switch (node.kind) {
    case "section":
      return f.title ?? "Section";
    case "entry":
      return [f.title, f.org].filter((x) => x !== undefined && x !== "").join(" · ") || "Entry";
    case "skills_row":
      return f.label ?? "Skills";
    default:
      return runsText(node) || (node.items ?? []).join(", ");
  }
}

export function asText(value: unknown): string {
  if (typeof value === "string") return value;
  if (Array.isArray(value)) return value.map(asText).join(", ");
  if (value === null || value === undefined) return "";
  if (typeof value === "object") {
    // A change's before / after: `{runs}` or `{text}` for a bullet, `{items}` for a skills row.
    const record = value as Record<string, unknown>;
    if (Array.isArray(record.runs)) {
      return record.runs
        .map((r: unknown) =>
          typeof r === "object" && r !== null && "text" in r ? asText(r.text) : "",
        )
        .join("");
    }
    if ("text" in record) return asText(record.text);
    if ("items" in record) return asText(record.items);
  }
  return JSON.stringify(value);
}
