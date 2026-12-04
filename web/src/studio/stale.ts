/**
 * The stale-compile guard (REVISED.md §7): an older compile never overwrites a newer preview.
 * Edits make new versions, and their PDFs arrive in any order. The preview only moves forward.
 */

import type { LayoutMap } from "../api/types.gen";

export interface Preview {
  version: number;
  pdfUrl: string;
  layout: LayoutMap | null;
}

/** The preview to show after `incoming` arrives: the newer of the two, never an older one. */
export function acceptPreview(current: Preview | null, incoming: Preview): Preview {
  if (current === null) return incoming;
  return incoming.version >= current.version ? incoming : current;
}

/** The newest document version seen so far: a late reply for an older version is ignored. */
export function acceptVersion<T extends { version: number }>(current: T | null, incoming: T): T {
  if (current === null) return incoming;
  return incoming.version >= current.version ? incoming : current;
}
