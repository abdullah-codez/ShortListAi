import * as pdfjs from "pdfjs-dist";
import workerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import { useEffect, useRef, useState } from "react";
import { nodeAt } from "./hit";
import type { Preview as PreviewState } from "./stale";

pdfjs.GlobalWorkerOptions.workerSrc = workerUrl;

const WIDTH_PX = 560; // page width on screen

/**
 * The compiled PDF with a click-to-select overlay. The overlay uses the layout map of the version
 * the picture shows, never a newer one (a stale map would select the wrong node).
 */
export function PreviewPane({
  preview,
  updating,
  selected,
  onSelect,
}: {
  preview: PreviewState | null;
  updating: boolean;
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  const [pages, setPages] = useState<{ canvasUrl: string; w: number; h: number }[]>([]);
  const [error, setError] = useState<string | null>(null);
  const url = preview?.pdfUrl ?? null;

  useEffect(() => {
    if (url === null) return;
    const state = { cancelled: false };
    void (async () => {
      try {
        const pdf = await pdfjs.getDocument(url).promise;
        const out: { canvasUrl: string; w: number; h: number }[] = [];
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
          out.push({ canvasUrl: canvas.toDataURL("image/png"), w: base.width, h: base.height });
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
    return <p className="p-6 text-sm text-slate-500">Preparing the preview…</p>;
  }
  const nodes = preview.layout?.nodes ?? {};
  return (
    <div ref={ref} className={`relative space-y-4 ${updating ? "opacity-60" : ""}`}>
      {updating && (
        <p
          role="status"
          className="sticky top-0 z-10 rounded bg-amber-100 p-1 text-center text-xs text-amber-900"
        >
          Updating the preview…
        </p>
      )}
      {error !== null && <p className="text-sm text-red-700">{error}</p>}
      {pages.map((page, index) => {
        const scale = WIDTH_PX / page.w;
        return (
          <div
            key={index}
            className="relative border border-slate-300 bg-white shadow-sm"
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
              selected !== null &&
              (nodes[selected] ?? [])
                .filter((b) => b.p === index)
                .map((b, i) => (
                  <div
                    key={i}
                    className="pointer-events-none absolute border-2 border-indigo-500 bg-indigo-500/10"
                    style={{
                      left: b.x0 * scale,
                      top: b.y0 * scale,
                      width: (b.x1 - b.x0) * scale,
                      height: (b.y1 - b.y0) * scale,
                    }}
                  />
                ))}
          </div>
        );
      })}
    </div>
  );
}
