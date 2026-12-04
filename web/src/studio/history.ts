/** Undo and redo are versions (API.md → revert). These stacks hold the versions to go back to. */

export interface History {
  past: number[];
  future: number[];
}

export const EMPTY_HISTORY: History = { past: [], future: [] };

/** An edit made while on `version` can be undone; a new edit clears redo. */
export function afterEdit(history: History, version: number): History {
  return { past: [...history.past, version], future: [] };
}

/** Undo from `current`: the version to revert to, and the stacks to keep once it succeeds. */
export function undo(history: History, current: number): { target: number; next: History } | null {
  const target = history.past[history.past.length - 1];
  if (target === undefined) return null;
  return {
    target,
    next: { past: history.past.slice(0, -1), future: [...history.future, current] },
  };
}

export function redo(history: History, current: number): { target: number; next: History } | null {
  const target = history.future[history.future.length - 1];
  if (target === undefined) return null;
  return {
    target,
    next: { past: [...history.past, current], future: history.future.slice(0, -1) },
  };
}
