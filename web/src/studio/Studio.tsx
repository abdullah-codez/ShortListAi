import { useCallback, useEffect, useState } from "react";
import { ApiError } from "../api/client";
import { api, download, type DocumentView, type RunInfo, type StudioOp } from "../api/http";
import { AtsMeter } from "../flow/AtsMeter";
import { JobTitle } from "./JobTitle";
import { liveMatch } from "./liveScore";
import { Button, ErrorNote } from "../flow/ui";
import type { Route } from "../state/route";
import { EMPTY_HISTORY, afterEdit, redo, undo, type History } from "./history";
import { Outline } from "./Outline";
import { ChangesPanel, CodePane, GapPanel, StylePanel } from "./Panels";
import { PreviewPane } from "./Preview";
import { acceptPreview, acceptVersion, type Preview } from "./stale";

type Tab = "changes" | "style" | "code";
const TERMINAL = new Set(["ok", "failed"]);
const POLL_MS = 1000;

export function Studio({ id, go }: { id: string; go: (route: Route) => void }) {
  const [doc, setDoc] = useState<DocumentView | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [history, setHistory] = useState<History>(EMPTY_HISTORY);
  const [selected, setSelected] = useState<string | null>(null);
  const [error, setError] = useState<Error | null>(null);
  const [run, setRun] = useState<RunInfo | null>(null);
  const [tab, setTab] = useState<Tab>("changes");
  const [busy, setBusy] = useState(false);
  const [highlight, setHighlight] = useState(true);

  const show = useCallback((incoming: DocumentView) => {
    setDoc((current) => acceptVersion(current, incoming));
    if (incoming.pdf_url !== null) {
      const next: Preview = {
        version: incoming.version,
        pdfUrl: incoming.pdf_url,
        layout: incoming.layout_map,
      };
      setPreview((current) => acceptPreview(current, next));
    }
  }, []);

  const fail = (caught: unknown) => {
    setError(caught instanceof Error ? caught : new Error(String(caught)));
  };

  useEffect(() => {
    api.getDocument(id).then(show, fail);
  }, [id, show]);

  // The tailoring run's gap note and coverage.
  const runId = doc?.run_id ?? null;
  useEffect(() => {
    if (runId === null) return;
    api.getRun(runId).then(setRun, () => {
      setRun(null);
    });
  }, [runId]);

  // Wait for the compile of the version on screen. Each reply is for one version, and
  // `acceptVersion` / `acceptPreview` only move forward, so a slow older reply can't win.
  const version = doc?.version ?? null;
  const status = doc?.compile_status ?? null;
  // Each reply (even one that still says "pending") bumps `polls`, so the next poll is scheduled.
  const [polls, setPolls] = useState(0);
  useEffect(() => {
    if (version === null || status === null || TERMINAL.has(status)) return;
    const timer = setTimeout(() => {
      const next = () => {
        setPolls((n) => n + 1);
      };
      api.getDocument(id, version).then(
        (d) => {
          show(d);
          next();
        },
        (caught: unknown) => {
          fail(caught);
          next();
        },
      );
    }, POLL_MS);
    return () => {
      clearTimeout(timer);
    };
  }, [id, version, status, polls, show]);

  const mutate = async (work: (current: DocumentView) => Promise<number>, record: boolean) => {
    if (doc === null || busy) return;
    setBusy(true);
    try {
      const next = await work(doc);
      if (record) setHistory((h) => afterEdit(h, doc.version));
      show(await api.getDocument(id, next));
      setError(null);
    } catch (caught) {
      fail(caught);
      if (caught instanceof ApiError && caught.code === "version_conflict") {
        api.getDocument(id).then(show, fail);
      }
    } finally {
      setBusy(false);
    }
  };

  // The meter follows the user's own edits (liveScore.ts): same formula as the backend.
  const ats = run?.ats == null || doc === null ? run?.ats : liveMatch(run.ats, doc.tree.root);
  const send = (ops: StudioOp[]) => {
    void mutate(async (current) => (await api.patch(id, current.version, ops)).version, true);
  };

  const step = (direction: "undo" | "redo") => {
    if (doc === null) return;
    const move = (direction === "undo" ? undo : redo)(history, doc.version);
    if (move === null) return;
    void mutate(async () => (await api.revert(id, move.target)).version, false).then(() => {
      setHistory(move.next);
    });
  };

  if (doc === null) {
    return (
      <main className="p-6">
        <ErrorNote error={error} />
        <p className="text-sm text-slate-500">Loading…</p>
      </main>
    );
  }
  const updating =
    !TERMINAL.has(doc.compile_status) || (preview !== null && preview.version !== doc.version);
  const failed = doc.compile_status === "failed";
  return (
    <div className="flex h-screen flex-col">
      <header className="flex flex-wrap items-center gap-2 border-b border-slate-200 p-2 text-sm">
        <button
          className="underline"
          onClick={() => {
            go({ page: "home" });
          }}
        >
          ← Your resumes
        </button>
        <span className="flex-1" />
        {run?.ats?.after !== undefined && (
          <label className="flex items-center gap-1 text-xs">
            <input
              type="checkbox"
              checked={highlight}
              onChange={(e) => {
                setHighlight(e.target.checked);
              }}
            />
            Highlight the job&apos;s keywords
          </label>
        )}
        <Button
          tone="plain"
          disabled={busy || history.past.length === 0}
          onClick={() => {
            step("undo");
          }}
        >
          Undo
        </Button>
        <Button
          tone="plain"
          disabled={busy || history.future.length === 0}
          onClick={() => {
            step("redo");
          }}
        >
          Redo
        </Button>
        {doc.pdf_url !== null && !updating && (
          <a
            className="rounded-md border border-slate-300 px-3 py-1.5"
            href={doc.pdf_url}
            download="resume.pdf"
          >
            Download PDF
          </a>
        )}
        <Button
          tone="plain"
          onClick={() => {
            void download(api.exportPath(id, "tex"), "resume.tex").catch(fail);
          }}
        >
          Download .tex
        </Button>
      </header>
      {run?.role?.relation === "different" && (
        <p
          role="alert"
          data-testid="role-warning"
          className="border-b border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900"
        >
          This resume is for a different kind of role than this job
          {run.role.posting_title !== null ? ` (${run.role.posting_title})` : ""}. We tailored what
          your resume backs up, but many requirements are missing: see the gap note. A resume
          written for this field will do better.
        </p>
      )}
      <ErrorNote error={error} />
      {failed && (
        <p role="alert" className="m-2 rounded bg-red-50 p-2 text-sm text-red-800">
          This version couldn't be turned into a PDF. Use Undo to go back.
        </p>
      )}
      <div className="grid min-h-0 flex-1 grid-cols-[320px_1fr_320px]">
        <aside className="overflow-auto border-r border-slate-200 p-2">
          <Outline root={doc.tree.root} selected={selected} select={setSelected} send={send} />
        </aside>
        <section className="overflow-auto bg-slate-100 p-4">
          <PreviewPane
            preview={preview}
            updating={updating}
            selected={selected}
            onSelect={setSelected}
            keywords={highlight && ats?.after !== undefined ? ats : null}
          />
        </section>
        <aside className="overflow-auto border-l border-slate-200 p-2">
          <nav className="mb-3 flex gap-1 text-sm" aria-label="Panels">
            {(["changes", "style", "code"] as const).map((t) => (
              <button
                key={t}
                className={`rounded px-2 py-1 ${tab === t ? "bg-slate-200 font-medium" : ""}`}
                onClick={() => {
                  setTab(t);
                }}
              >
                {t === "changes" ? "Changes" : t === "style" ? "Style" : "Code"}
              </button>
            ))}
          </nav>
          {tab === "changes" && (
            <div className="space-y-4">
              {ats != null && <AtsMeter match={ats} />}
              {run?.role?.posting_title != null && (
                <JobTitle title={run.role.posting_title} root={doc.tree.root} send={send} />
              )}
              <ChangesPanel changes={doc.changes ?? []} send={send} />
              <GapPanel coverage={run?.coverage ?? null} note={run?.gap_note ?? null} />
            </div>
          )}
          {tab === "style" && <StylePanel style={doc.style} send={send} disabled={busy} />}
          {tab === "code" && <CodePane documentId={id} version={doc.version} />}
        </aside>
      </div>
    </div>
  );
}
