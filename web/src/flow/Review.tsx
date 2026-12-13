import { ArrowRight } from "lucide-react";
import { useState } from "react";
import { ApiError } from "../api/client";
import { api, type Review } from "../api/http";
import { usePoll } from "../state/usePoll";
import type { Route } from "../state/route";
import { Button, ErrorNote, Notice, Page, Skeleton } from "./ui";

const PRESETS: { id: string; label: string }[] = [
  { id: "classic_serif", label: "Classic serif" },
  { id: "modern_sans", label: "Modern sans" },
];

const path = (url: string) => url.split("?")[0] ?? url;

/** The same screen, ignoring the signed links' changing query strings. */
function sameReview(a: Review | null, b: Review | null): boolean {
  if (a === null || b === null) return a === b;
  const key = (r: Review) =>
    JSON.stringify([
      r.status,
      r.replica_ready,
      r.can_accept,
      r.reasons,
      r.missing_lines,
      r.original_pages.map(path),
      r.replica_pages.map(path),
    ]);
  return key(a) === key(b);
}

/** Original and replica pages side by side, then **Looks right** or a template to switch to. */
export function ReviewScreen({ id, go }: { id: string; go: (route: Route) => void }) {
  const { value: review, error } = usePoll(
    () =>
      api.review(id).catch((e: unknown) => {
        // `409 not_ready` while ingest runs: keep waiting.
        if (e instanceof ApiError && e.status === 409) return null;
        throw e;
      }),
    // Done waiting once ingest has settled; only a "ready" resume still waits for its pictures.
    (r) => r !== null && (r.replica_ready || r.status !== "ready"),
    1500,
    sameReview,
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
      <Page step={1} title="Reading your resume" lead="This takes about half a minute.">
        <ErrorNote error={error} />
        <Skeleton lines={5} />
      </Page>
    );
  }
  const unsupported = review.status === "unsupported" || review.status === "failed";
  const pictures = (title: string, pages: string[], alt: string) => (
    <figure>
      <figcaption className="mb-2 text-sm font-bold">{title}</figcaption>
      {pages.map((src) => (
        <img key={src} src={src} alt={alt} className="mb-4 w-full bg-paper shadow-sheet" />
      ))}
      {pages.length === 0 && <p className="text-sm text-muted">No picture yet.</p>}
    </figure>
  );
  return (
    <Page
      step={1}
      wide
      title="Does this look like your resume?"
      lead="Compare the two. Tailored versions keep the look of the one marked Our version."
    >
      <ErrorNote error={actionError ?? error} />
      {!review.replica_ready && review.status !== "ready" && (
        <Notice role="status" tone="warning" className="mb-4">
          We couldn&apos;t build a copy of this resume that keeps all your text, so there is no
          preview. Pick a clean template below to rebuild it from the text we read, or try another
          PDF.
        </Notice>
      )}
      {review.reasons.length > 0 && (
        <Notice tone="warning" className="mb-4">
          <ul className="list-disc pl-4">
            {review.reasons.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
        </Notice>
      )}
      {review.missing_lines.length > 0 && (
        <details className="mb-4 rounded-lg border-2 border-ink bg-paper p-3 text-sm" open>
          <summary className="font-semibold">
            These lines could not be placed ({review.missing_lines.length})
          </summary>
          <ul className="list-disc pl-6">
            {review.missing_lines.map((l) => (
              <li key={l}>{l}</li>
            ))}
          </ul>
        </details>
      )}
      {review.fonts_substituted.length > 0 && (
        <p className="mb-4 text-sm text-muted">
          Fonts we swapped for close ones: {review.fonts_substituted.join(", ")}.
        </p>
      )}
      <div className="mb-4 grid grid-cols-1 gap-6 md:grid-cols-2">
        {pictures("Your PDF", review.original_pages, "Original page")}
        {pictures("Our version", review.replica_pages, "Replica page")}
      </div>
      {unsupported ? (
        <Notice tone="danger">
          We can&apos;t reproduce this layout yet. Try a PDF exported from Word, Google Docs or
          LaTeX.
        </Notice>
      ) : (
        // Pinned to the bottom: page pictures are tall, and the choice must stay in view.
        <div className="sticky bottom-3 flex flex-wrap items-center gap-2 rounded-lg border-2 border-ink bg-paper p-3 shadow-hard">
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
            <ArrowRight aria-hidden="true" className="h-4 w-4" />
          </Button>
          <span className="text-sm text-muted">or use a clean template:</span>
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
