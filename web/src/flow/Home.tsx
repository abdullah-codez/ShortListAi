import {
  AlertTriangle,
  ArrowRight,
  CircleCheck,
  CircleX,
  Clock,
  FileText,
  Upload,
} from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { api, type DocumentRow, type ResumeRow } from "../api/http";
import type { Route } from "../state/route";
import { buttonClass } from "./styles";
import {
  AppHeader,
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorNote,
  Marker,
  type BadgeTone,
} from "./ui";

const STATUS_WORDS: Record<ResumeRow["status"], string> = {
  ingesting: "Reading your resume…",
  ready: "Ready",
  needs_review: "Needs a look",
  unsupported: "Can't be reproduced yet",
  failed: "Failed",
};

const ICON = "h-3.5 w-3.5";
const STATUS_LOOK: Record<ResumeRow["status"], { tone: BadgeTone; icon: ReactNode }> = {
  ingesting: { tone: "neutral", icon: <Clock aria-hidden="true" className={ICON} /> },
  ready: { tone: "success", icon: <CircleCheck aria-hidden="true" className={ICON} /> },
  needs_review: { tone: "warning", icon: <AlertTriangle aria-hidden="true" className={ICON} /> },
  unsupported: { tone: "danger", icon: <CircleX aria-hidden="true" className={ICON} /> },
  failed: { tone: "danger", icon: <CircleX aria-hidden="true" className={ICON} /> },
};

const ROW =
  "flex flex-wrap items-center justify-between gap-3 rounded-lg border-2 border-ink bg-paper p-3 " +
  "shadow-hard-sm";

export function Home({ go }: { go: (route: Route) => void }) {
  const [resumes, setResumes] = useState<ResumeRow[]>([]);
  const [docs, setDocs] = useState<DocumentRow[]>([]);
  const [error, setError] = useState<Error | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const state = { off: false };
    Promise.all([api.listResumes(), api.listDocuments()]).then(
      ([r, d]) => {
        if (state.off) return;
        setResumes(r);
        setDocs(d.filter((x) => x.kind === "tailored"));
      },
      (caught: unknown) => {
        if (!state.off) setError(caught instanceof Error ? caught : new Error(String(caught)));
      },
    );
    return () => {
      state.off = true;
    };
  }, []);

  const upload = async (file: File | undefined) => {
    if (file === undefined) return;
    setBusy(true);
    try {
      const { resume_id } = await api.upload(file);
      go({ page: "review", id: resume_id });
    } catch (caught) {
      setError(caught instanceof Error ? caught : new Error(String(caught)));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-[100dvh]">
      <AppHeader step={0} />
      <main className="mx-auto max-w-5xl px-4 py-8 sm:px-6">
        <ErrorNote error={error} />
        <div className="mb-12 grid items-center gap-8 md:grid-cols-[1.2fr_1fr]">
          <div>
            <h1 className="mb-4 text-4xl leading-tight font-extrabold tracking-tight">
              Your resume, rewritten for <Marker>one job at a time.</Marker>
            </h1>
            <p className="max-w-[55ch] text-muted">
              Upload the PDF you already use. We keep its look, rewrite its words for the job you
              paste, and only claim what you can back up.
            </p>
          </div>
          <Card className="text-center">
            <Upload aria-hidden="true" className="mx-auto mb-2 h-8 w-8" />
            <h2 className="text-lg font-bold">Start with your resume</h2>
            <p className="mb-4 text-sm text-muted">One PDF file. Next, you check our copy of it.</p>
            <label
              className={`${buttonClass("primary")} cursor-pointer has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-sea`}
            >
              {busy ? "Uploading…" : "Choose a PDF"}
              <input
                type="file"
                accept="application/pdf"
                className="sr-only"
                disabled={busy}
                onChange={(e) => void upload(e.target.files?.[0])}
              />
            </label>
          </Card>
        </div>

        <div className="grid gap-8 md:grid-cols-[1.4fr_1fr]">
          <section>
            <h2 className="mb-3 text-xl font-bold">Your resumes</h2>
            {resumes.length === 0 ? (
              <EmptyState title="Nothing uploaded yet.">
                Choose a PDF above and it will show up here.
              </EmptyState>
            ) : (
              <ul className="space-y-3">
                {resumes.map((r) => (
                  <li key={r.resume_id} className={ROW}>
                    <span className="flex min-w-0 flex-wrap items-center gap-2">
                      <FileText aria-hidden="true" className="h-5 w-5 shrink-0" />
                      <span className="min-w-0 text-sm font-semibold break-all">{r.filename}</span>
                      <Badge tone={STATUS_LOOK[r.status].tone} icon={STATUS_LOOK[r.status].icon}>
                        {STATUS_WORDS[r.status]}
                      </Badge>
                    </span>
                    {r.status === "ready" ? (
                      <Button
                        onClick={() => {
                          go({ page: "jd", id: r.resume_id });
                        }}
                      >
                        Tailor to a job
                        <ArrowRight aria-hidden="true" className="h-4 w-4" />
                      </Button>
                    ) : r.status === "needs_review" || r.status === "unsupported" ? (
                      <Button
                        tone="plain"
                        onClick={() => {
                          go({ page: "review", id: r.resume_id });
                        }}
                      >
                        Review
                      </Button>
                    ) : null}
                  </li>
                ))}
              </ul>
            )}
          </section>
          <section>
            <h2 className="mb-3 text-xl font-bold">Tailored resumes</h2>
            {docs.length === 0 ? (
              <EmptyState title="None yet.">
                After you tailor a resume to a job, you can reopen it here.
              </EmptyState>
            ) : (
              <ul className="space-y-3">
                {docs.map((d) => (
                  <li key={d.id} className={ROW}>
                    <span className="text-sm">
                      <span className="block text-xs text-muted">Tailored on</span>
                      {new Date(d.created_at).toLocaleString()}
                    </span>
                    <Button
                      tone="plain"
                      onClick={() => {
                        go({ page: "doc", id: d.id });
                      }}
                    >
                      Open
                    </Button>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      </main>
    </div>
  );
}
