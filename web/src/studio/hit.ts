import type { Box } from "../api/types.gen";

/** The node under a click: the smallest layout box that contains the point (PDF points). */
export function nodeAt(
  nodes: Record<string, Box[]>,
  page: number,
  x: number,
  y: number,
): string | null {
  let best: { id: string; area: number } | null = null;
  for (const [id, boxes] of Object.entries(nodes)) {
    for (const b of boxes) {
      if (b.p !== page || x < b.x0 || x > b.x1 || y < b.y0 || y > b.y1) continue;
      const area = (b.x1 - b.x0) * (b.y1 - b.y0);
      if (best === null || area < best.area) best = { id, area };
    }
  }
  return best?.id ?? null;
}
