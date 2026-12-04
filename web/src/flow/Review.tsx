import { useState } from "react";
import { ApiError } from "../api/client";
import { api } from "../api/http";
import { usePoll } from "../state/usePoll";
import type { Route } from "../state/route";
import { Button, ErrorNote, Page } from "./ui";

const PRESETS: { id: string; label: string }[] = [
  { id: "classic_serif", label: "Classic serif" },
  { id: "modern_sans", label: "Modern sans" },
];

/** Original and replica pages side by side, then **Looks right** or a template to switch to. */
export function Review({ id, go }: { id: string; go: (route: Route) => void }) {
  const { value: review, error } = usePoll(
    () =>
      api.review(id).catch((e: unknown) => {
        // `409 not_ready` while ingest runs: keep waiting.
        if (e instanceof ApiError && e.status === 409) return null;
        throw e;
      }),
    (r) => r !== null && (r.replica_ready || r.status === "unsupported" || r.status === "failed"),
  );
  const [actionError, setActionError] = useState<Error | null>(null);
  const [busy, setBusy] = useState(false);

  const act = async (work: () => Promise<void>) => {
    setBusy(true);
    try {
      await work();
    } catch (caught) {
      setActionError(caught instanceof Error ? caught : new Error(String(caught)));
    } finally {
      setBusy(false);
    }
  };

  if (review === null) {
    return (
      <Page title="Reading your resume">
        <ErrorNote error={error} />
        <p className="text-sm text-slate-600">This takes about half a minute.</p>
      </Page>
    );
  }
  const unsupported = review.status === "unsupported" || review.status === "failed";
  return (
    <Page title="Does this look like your resume?">
      <ErrorNote error={actionError ?? error} />
      {review.reasons.length > 0 && (
        <ul className="mb-3 list-disc rounded-md bg-amber-50 p-3 pl-6 text-sm text-amber-900">
          {review.reasons.map((r) => (
            <li key={r}>{r}</li>
          ))}
        </ul>
      )}
      {review.missing_lines.length > 0 && (
        <details className="mb-3 text-sm" open>
          <summary>These lines could not be placed ({review.missing_lines.length})</summary>
          <ul className="list-disc pl-6">
            {review.missing_lines.map((l) => (
              <li key={l}>{l}</li>
            ))}
          </ul>
        </details>
      )}
      {review.fonts_substituted.length > 0 && (
        <p className="mb-3 text-sm text-slate-600">
          Fonts we swapped for close ones: {review.fonts_substituted.join(", ")}.
        </p>
      )}
      <div className="mb-4 grid grid-cols-2 gap-3">
        <figure>
          <figcaption className="mb-1 text-xs font-medium text-slate-500">Your PDF</figcaption>
          {review.original_pages.map((src) => (
            <img
              key={src}
              src={src}
              alt="Original page"
              className="mb-2 w-full border border-slate-200"
            />
          ))}
        </figure>
        <figure>
          <figcaption className="mb-1 text-xs font-medium text-slate-500">Our version</figcaption>
          {review.replica_pages.map((src) => (
            <img
              key={src}
              src={src}
              alt="Replica page"
              className="mb-2 w-full border border-slate-200"
            />
          ))}
        </figure>
      </div>
      {unsupported ? (
        <p className="text-sm text-slate-700">
          We can't reproduce this layout yet. Try a PDF exported from Word, Google Docs or LaTeX.
        </p>
      ) : (
        <div className="flex flex-wrap items-center gap-2">
          <Button
            disabled={busy || !review.can_accept}
            onClick={() =>
              void act(async () => {
                await api.accept(id);
                go({ page: "jd", id });
              })
            }
          >
            Looks right
          </Button>
          <span className="text-sm text-slate-500">or use a clean template:</span>
          {PRESETS.map((p) => (
            <Button
              key={p.id}
              tone="plain"
              disabled={busy}
              onClick={() =>
                void act(async () => {
                  await api.template(id, p.id);
                  go({ page: "jd", id });
                })
              }
            >
              {p.label}
            </Button>
          ))}
        </div>
      )}
    </Page>
  );
}
