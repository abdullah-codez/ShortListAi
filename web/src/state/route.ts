/** A tiny hash router: `#/resume/<id>/review`, `#/run/<id>`, `#/doc/<id>`. Survives a reload. */

import { useCallback, useEffect, useState } from "react";

export type Route =
  | { page: "home" }
  | { page: "review"; id: string }
  | { page: "jd"; id: string }
  | { page: "run"; id: string }
  | { page: "doc"; id: string; runId?: string };

export function parseRoute(hash: string): Route {
  const [, kind, id, extra] = hash.replace(/^#/, "").split("/");
  if (kind === "resume" && id !== undefined && extra === "review") return { page: "review", id };
  if (kind === "resume" && id !== undefined && extra === "tailor") return { page: "jd", id };
  if (kind === "run" && id !== undefined) return { page: "run", id };
  if (kind === "doc" && id !== undefined) {
    return extra === undefined ? { page: "doc", id } : { page: "doc", id, runId: extra };
  }
  return { page: "home" };
}

export function hashFor(route: Route): string {
  switch (route.page) {
    case "home":
      return "#/";
    case "review":
      return `#/resume/${route.id}/review`;
    case "jd":
      return `#/resume/${route.id}/tailor`;
    case "run":
      return `#/run/${route.id}`;
    case "doc":
      return route.runId === undefined ? `#/doc/${route.id}` : `#/doc/${route.id}/${route.runId}`;
  }
}

export function useRoute(): [Route, (route: Route) => void] {
  const [route, setRoute] = useState<Route>(() => parseRoute(window.location.hash));
  useEffect(() => {
    const onChange = () => {
      setRoute(parseRoute(window.location.hash));
    };
    window.addEventListener("hashchange", onChange);
    return () => {
      window.removeEventListener("hashchange", onChange);
    };
  }, []);
  const go = useCallback((next: Route) => {
    window.location.hash = hashFor(next);
  }, []);
  return [route, go];
}
