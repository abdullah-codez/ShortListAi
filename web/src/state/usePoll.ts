import { useEffect, useRef, useState } from "react";

/**
 * Call `fetcher` now and every `everyMs` until `stop(result)` is true or the component goes away.
 * A failed call is reported in `error` and polling continues (a flaky network shouldn't end it).
 */
export function usePoll<T>(
  fetcher: () => Promise<T>,
  stop: (value: T) => boolean,
  everyMs = 1500,
): { value: T | null; error: Error | null } {
  const [value, setValue] = useState<T | null>(null);
  const [error, setError] = useState<Error | null>(null);
  const latest = useRef({ fetcher, stop });
  useEffect(() => {
    latest.current = { fetcher, stop };
  });
  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const tick = async () => {
      try {
        const next = await latest.current.fetcher();
        if (cancelled) return;
        setValue(next);
        setError(null);
        if (latest.current.stop(next)) return;
      } catch (caught) {
        if (cancelled) return;
        setError(caught instanceof Error ? caught : new Error(String(caught)));
      }
      timer = setTimeout(() => void tick(), everyMs);
    };
    void tick();
    return () => {
      cancelled = true;
      if (timer !== undefined) clearTimeout(timer);
    };
  }, [everyMs]);
  return { value, error };
}
