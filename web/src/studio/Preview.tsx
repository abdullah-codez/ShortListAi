import { ArrowUpRight, RefreshCw } from "lucide-react";
import * as pdfjs from "pdfjs-dist";
import workerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import { useEffect, useRef, useState } from "react";
import { Notice, Skeleton } from "../flow/ui";
import { nodeAt } from "./hit";
import type { AtsMatch } from "../api/http";
import { keywordSpots, keywordsOf, type KeywordSpot } from "./keywords";
import { linkSpots, type LinkSpot } from "./links";
import type { Preview as PreviewState } from "./stale";

pdfjs.GlobalWorkerOptions.workerSrc = workerUrl;

const WIDTH_PX = 560; // page width on screen

interface PageImage {
  canvasUrl: string;
  w: number;
  h: number;
  links: LinkSpot[];
  /** pdf.js text runs, kept so keyword highlights can be placed without re-reading the PDF. */
  text: unknown[];
}

/**
 * The compiled PDF with a click-to-select overlay. The overlay uses the layout map of the version
 * the picture shows, never a newer one (a stale map would select the wrong node).
 */
export function PreviewPane({
  preview,
  updating,
  selected,
  onSelect,
  keywords = null,
}: {
  preview: PreviewState | null;
  updating: boolean;
  selected: string | null;
  onSelect: (id: string) => void;
  /** Highlight the job's keywords the tailored version shows (the ATS match, D-85). */
  keywords?: AtsMatch | null;
}) {
  const [pages, setPages] = useState<PageImage[]>([]);
  const [error, setError] = useState<string | null>(null);
  const url = preview?.pdfUrl ?? null;

  useEffect(() => {
    if (url === null) return;
    const state = { cancelled: false };
    void (async () => {
      try {
        const pdf = await pdfjs.getDocument(url).promise;
        const out: PageImage[] = [];
        for (let n = 1; n <= pdf.numPages; n += 1) {
          const page = await pdf.getPage(n);
          const base = page.getViewport({ scale: 1 });
          const scale = (WIDTH_PX / base.width) * 2; // 2x for sharpness
          const viewport = page.getViewport({ scale });
          const canvas = document.createElement("canvas");
          canvas.width = viewport.width;
          canvas.height = viewport.height;
          const context = canvas.getContext("2d");
          if (context === null) throw new Error("no canvas");
          await page.render({ canvasContext: context, viewport }).promise;
          const links = linkSpots(await page.getAnnotations(), base.height);
          const text = (await page.getTextContent()).items as unknown[];
          out.push({
            canvasUrl: canvas.toDataURL("image/png"),
            w: base.width,
            h: base.height,
            links,
            text,
          });
        }
        if (!state.cancelled) {
          setPages(out);
          setError(null);
        }
      } catch {
        if (!state.cancelled) setError("The preview couldn't be drawn.");
      }
    })();
    return () => {
      state.cancelled = true;
    };
  }, [url]);

  const ref = useRef<HTMLDivElement>(null);
  if (preview === null) {
    return (
      <div className="max-w-md p-6">
        <p className="mb-3 text-sm text-muted">Preparing the preview…</p>
        <Skeleton lines={6} />
      </div>
    );
  }
  const nodes = preview.layout?.nodes ?? {};
  const terms = keywords === null ? [] : keywordsOf(keywords);
  return (
    <div ref={ref} className={`relative space-y-4 ${updating ? "opacity-60" : ""}`}>
      {updating && (
        <p
          role="status"
          className="sticky top-0 z-10 flex items-center justify-center gap-1.5 rounded-lg border-2 border-ink bg-sun-soft p-1 text-xs font-semibold"
        >
          <RefreshCw aria-hidden="true" className="h-3.5 w-3.5" />
          Updating the preview…
        </p>
      )}
      {error !== null && <Notice tone="danger">{error}</Notice>}
      {pages.map((page, index) => {
        const scale = WIDTH_PX / page.w;
        return (
          <div
            key={index}
            className="relative bg-white shadow-sheet"
            style={{ width: WIDTH_PX, height: page.h * scale }}
            onClick={(e) => {
              if (updating) return;
              const rect = e.currentTarget.getBoundingClientRect();
              const id = nodeAt(
                nodes,
                index,
                (e.clientX - rect.left) / scale,
                (e.clientY - rect.top) / scale,
              );
              if (id !== null) onSelect(id);
            }}
          >
            <img
              src={page.canvasUrl}
              alt={`Page ${String(index + 1)}`}
              className="absolute inset-0 h-full w-full"
            />
            {!updating &&
              keywordSpots(page.text, page.h, terms).map((spot: KeywordSpot, i) => (
                <div
                  key={`kw-${String(i)}`}
                  data-testid="keyword-highlight"
                  title={`${spot.added ? "Added by tailoring" : "Already on your resume"}: matches "${spot.requirement}"`}
                  className={`absolute rounded-sm mix-blend-multiply ${spot.added ? "border-b-2 border-dashed border-leaf bg-leaf/30" : "bg-sun/60"}`}
                  style={{
                    left: spot.x0 * scale,
                    top: spot.y0 * scale,
                    width: (spot.x1 - spot.x0) * scale,
                    height: (spot.y1 - spot.y0) * scale,
                  }}
                />
              ))}
            {!updating &&
              selected !== null &&
              (nodes[selected] ?? [])
                .filter((b) => b.p === index)
                .map((b, i) => (
                  <div
                    key={i}
                    className="pointer-events-none absolute border-2 border-sea bg-sea/10"
                    style={{
                      left: b.x0 * scale,
                      top: b.y0 * scale,
                      width: (b.x1 - b.x0) * scale,
                      height: (b.y1 - b.y0) * scale,
                    }}
                  />
                ))}
            {page.links.map((link, i) => (
              // A small badge, not the whole link area: a click on the text still selects it.
              <a
                key={`link-${String(i)}`}
                href={link.url}
                target="_blank"
                rel="noopener noreferrer"
                title={link.url}
                aria-label={`Open ${link.url}`}
                className="absolute flex h-3 w-3 -translate-y-2/3 items-center justify-center rounded-full bg-sea text-white opacity-80 hover:opacity-100"
                style={{ left: link.x1 * scale + 1, top: link.y0 * scale }}
                onClick={(e) => {
                  e.stopPropagation();
                }}
              >
                <ArrowUpRight aria-hidden="true" className="h-2.5 w-2.5" />
              </a>
            ))}
          </div>
        );
      })}
    </div>
  );
}
