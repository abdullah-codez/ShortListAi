import type { Node } from "../api/types.gen";

/** The header's text line (the title under the name), or null: the only headline node (D-87). */
export function headlineOf(root: Node): Node | null {
  const header = (root.children ?? []).find((n) => n.kind === "header");
  return (
    (header?.children ?? []).find((c) => c.kind === "contact" && c.fields?.type === "text") ?? null
  );
}
