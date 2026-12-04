import { useEffect, useState } from "react";
import { api, setToken, type DocumentRow, type ResumeRow } from "../api/http";
import type { Route } from "../state/route";
import { Button, ErrorNote, Page } from "./ui";

const STATUS_WORDS: Record<ResumeRow["status"], string> = {
  ingesting: "Reading your resume…",
  ready: "Ready",
  needs_review: "Needs a look",
  unsupported: "Can't be reproduced yet",
  failed: "Failed",
};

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
    <Page title="ShortListAI">
      <ErrorNote error={error} />
      <section className="mb-6 rounded-lg border border-dashed border-slate-300 p-6 text-center">
        <p className="mb-3 text-sm text-slate-700">
          Upload your resume as a PDF. We keep its look and tailor its words to one job at a time.
        </p>
        <label className="inline-block cursor-pointer rounded-md bg-indigo-600 px-3 py-1.5 text-sm font-medium text-white">
          {busy ? "Uploading…" : "Choose a PDF"}
          <input
            type="file"
            accept="application/pdf"
            className="sr-only"
            disabled={busy}
            onChange={(e) => void upload(e.target.files?.[0])}
          />
        </label>
      </section>
      <h2 className="mb-2 font-medium">Your resumes</h2>
      <ul className="mb-6 space-y-2">
        {resumes.map((r) => (
          <li
            key={r.resume_id}
            className="flex items-center justify-between rounded-md border border-slate-200 p-3"
          >
            <span className="text-sm">
              {r.filename} <span className="text-slate-500">· {STATUS_WORDS[r.status]}</span>
            </span>
            {r.status === "ready" ? (
              <Button
                onClick={() => {
                  go({ page: "jd", id: r.resume_id });
                }}
              >
                Tailor to a job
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
        {resumes.length === 0 && <li className="text-sm text-slate-500">Nothing uploaded yet.</li>}
      </ul>
      <h2 className="mb-2 font-medium">Tailored resumes</h2>
      <ul className="space-y-2">
        {docs.map((d) => (
          <li
            key={d.id}
            className="flex items-center justify-between rounded-md border border-slate-200 p-3"
          >
            <span className="text-sm text-slate-700">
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
        {docs.length === 0 && <li className="text-sm text-slate-500">None yet.</li>}
      </ul>
      <p className="mt-8 text-xs text-slate-500">
        <button
          className="underline"
          onClick={() => {
            setToken(null);
            window.location.reload();
          }}
        >
          Sign out
        </button>
      </p>
    </Page>
  );
}
