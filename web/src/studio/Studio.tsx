import { Code2, Download, FileCode, ListChecks, Palette, Redo2, Undo2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { ApiError } from "../api/client";
import { api, download, type DocumentView, type RunInfo, type StudioOp } from "../api/http";
import { AtsMeter } from "../flow/AtsMeter";
import { JobTitle } from "./JobTitle";
import { liveMatch } from "./liveScore";
import { buttonClass } from "../flow/styles";
import { AppHeader, Button, ErrorNote, Notice, Skeleton, Tabs } from "../flow/ui";
import { EMPTY_HISTORY, afterEdit, redo, undo, type History } from "./history";
import { Outline } from "./Outline";
import { ChangesPanel, CodePane, GapPanel, StylePanel } from "./Panels";
import { PreviewPane } from "./Preview";
import { acceptPreview, acceptVersion, type Preview } from "./stale";

type Tab = "changes" | "style" | "code";
/** Narrow screens show one column at a time. */
type Pane = "text" | "preview" | "panels";

const TAB_ICON = "h-4 w-4";
const TABS = [
  { id: "changes", label: "Changes", icon: <ListChecks aria-hidden="true" className={TAB_ICON} /> },
  { id: "style", label: "Style", icon: <Palette aria-hidden="true" className={TAB_ICON} /> },
  { id: "code", label: "Code", icon: <Code2 aria-hidden="true" className={TAB_ICON} /> },
] as const;
const TAB_HELP: Record<Tab, string> = {
  changes: "What tailoring rewrote, how well it matches the job, and what is still missing.",
  style: "Fonts, spacing and colours. Your words don't change.",
  code: "The LaTeX behind the page you see. Read only.",
};
const PANES = [
  { id: "text", label: "Edit text" },
  { id: "preview", label: "Preview" },
  { id: "panels", label: "Review" },
] as const;
const TERMINAL = new Set(["ok", "failed"]);
const POLL_MS = 1000;

export function Studio({ id }: { id: string }) {
  const [doc, setDoc] = useState<DocumentView | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [history, setHistory] = useState<History>(EMPTY_HISTORY);
  const [selected, setSelected] = useState<string | null>(null);
  const [error, setError] = useState<Error | null>(null);
  const [run, setRun] = useState<RunInfo | null>(null);
  const [tab, setTab] = useState<Tab>("changes");
  const [busy, setBusy] = useState(false);
  const [highlight, setHighlight] = useState(true);
  const [pane, setPane] = useState<Pane>("preview");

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
      <div className="min-h-[100dvh]">
        <AppHeader step={4} />
        <main className="max-w-md p-6">
          <ErrorNote error={error} />
          <p className="mb-3 text-sm text-muted">Loading…</p>
          <Skeleton />
        </main>
      </div>
    );
  }
  const updating =
    !TERMINAL.has(doc.compile_status) || (preview !== null && preview.version !== doc.version);
  const failed = doc.compile_status === "failed";
  const canHighlight = run?.ats?.after !== undefined;
  const column = (name: Pane) => (pane === name ? "" : "max-md:hidden");
  return (
    <div className="flex min-h-[100dvh] flex-col md:h-[100dvh]">
      <AppHeader step={4} />
      <div
        role="toolbar"
        aria-label="Document"
        className="flex flex-wrap items-center gap-2 border-b-2 border-ink bg-paper px-4 py-2 text-sm"
      >
        <Button
          tone="plain"
          size="sm"
          title="Go back one version"
          disabled={busy || history.past.length === 0}
          onClick={() => {
            step("undo");
          }}
        >
          <Undo2 aria-hidden="true" className="h-4 w-4" />
          Undo
        </Button>
        <Button
          tone="plain"
          size="sm"
          title="Bring back what you just undid"
          disabled={busy || history.future.length === 0}
          onClick={() => {
            step("redo");
          }}
        >
          <Redo2 aria-hidden="true" className="h-4 w-4" />
          Redo
        </Button>
        {canHighlight && (
          <label
            className="ml-2 flex cursor-pointer items-center gap-1.5 text-xs font-semibold"
            title="Marks the job's keywords on the preview. The marks are not part of your PDF."
          >
            <input
              type="checkbox"
              className="h-4 w-4"
              checked={highlight}
              onChange={(e) => {
                setHighlight(e.target.checked);
              }}
            />
            Highlight the job&apos;s keywords
          </label>
        )}
        <span className="flex-1" />
        <Button
          tone="plain"
          size="sm"
          title="The LaTeX source, for Overleaf or your own compiler"
          onClick={() => {
            void download(api.exportPath(id, "tex"), "resume.tex").catch(fail);
          }}
        >
          <FileCode aria-hidden="true" className="h-4 w-4" />
          Download .tex
        </Button>
        {doc.pdf_url !== null && !updating ? (
          <a className={buttonClass("primary", "sm")} href={doc.pdf_url} download="resume.pdf">
            <Download aria-hidden="true" className="h-4 w-4" />
            Download PDF
          </a>
        ) : (
          // Stays in place while the PDF is made, so the main action never jumps around.
          <Button size="sm" disabled title="The PDF isn't ready yet">
            <Download aria-hidden="true" className="h-4 w-4" />
            Download PDF
          </Button>
        )}
      </div>
      {run?.role?.relation === "different" && (
        <Notice role="alert" data-testid="role-warning" tone="warning" className="mx-3 mt-3">
          This resume is for a different kind of role than this job
          {run.role.posting_title !== null ? ` (${run.role.posting_title})` : ""}. We tailored what
          your resume backs up, but many requirements are missing: see the gap note. A resume
          written for this field will do better.
        </Notice>
      )}
      <div className="px-3">
        <ErrorNote error={error} />
      </div>
      {failed && (
        <Notice role="alert" tone="danger" className="m-3">
          This version couldn&apos;t be turned into a PDF. Use Undo to go back.
        </Notice>
      )}
      <div className="px-3 pt-3 md:hidden">
        <Tabs label="View" tabs={PANES} current={pane} onSelect={setPane} />
      </div>
      <div className="grid min-h-0 flex-1 grid-cols-1 md:grid-cols-[17rem_minmax(0,1fr)_18rem] xl:grid-cols-[20rem_minmax(0,1fr)_21rem]">
        <aside
          aria-label="Resume text"
          className={`overflow-auto p-3 md:border-r-2 md:border-ink ${column("text")}`}
        >
          <h2 className="font-bold">Your resume text</h2>
          <p className="mb-3 text-xs text-muted">
            Click any text to change it. Drag the handle to reorder. The eye hides a line without
            deleting it.
          </p>
          <Outline root={doc.tree.root} selected={selected} select={setSelected} send={send} />
        </aside>
        <section aria-label="Preview" className={`overflow-auto p-4 ${column("preview")}`}>
          {highlight && canHighlight && (
            <p className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs">
              <span className="flex items-center gap-1.5">
                <span
                  aria-hidden="true"
                  className="h-3 w-5 border-b-2 border-dashed border-leaf bg-leaf/30"
                />
                Green, dashed line: added by tailoring
              </span>
              <span className="flex items-center gap-1.5">
                <span aria-hidden="true" className="h-3 w-5 bg-sun/60" />
                Yellow: already on your resume
              </span>
            </p>
          )}
          <PreviewPane
            preview={preview}
            updating={updating}
            selected={selected}
            onSelect={setSelected}
            keywords={highlight && ats?.after !== undefined ? ats : null}
          />
        </section>
        <aside
          aria-label="Review and style"
          className={`overflow-auto p-3 md:border-l-2 md:border-ink ${column("panels")}`}
        >
          <Tabs label="Panels" tabs={TABS} current={tab} onSelect={setTab} />
          <p className="mt-2 mb-3 text-xs text-muted">{TAB_HELP[tab]}</p>
          <div role="tabpanel" aria-label={tab}>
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
          </div>
        </aside>
      </div>
    </div>
  );
}
