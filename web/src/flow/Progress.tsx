import { useEffect } from "react";
import { api, type RunInfo } from "../api/http";
import { usePoll } from "../state/usePoll";
import type { Route } from "../state/route";
import { AtsMeter } from "./AtsMeter";
import { Cards } from "./Cards";
import { ErrorNote, Page } from "./ui";

const STAGES: [string, string][] = [
  ["facts", "Reading what your resume shows"],
  ["requirements", "Reading the job description"],
  ["claims", "Matching the job to your experience"],
  ["cards", "A few questions for you"],
  ["writing", "Tailoring the wording"],
  ["done", "Done"],
];

const FAILURES: Record<string, string> = {
  model_unavailable:
    "The writing service is unavailable right now. Nothing was used from today's quota.",
  budget_exceeded: "This job description was too much for one run. Try a shorter one.",
  text_too_long: "That job description is too long.",
  role_mismatch:
    "This resume is for a different kind of role than this job, so tailoring it wouldn't help. " +
    "Upload a resume for this field, or tailor this one to a job closer to it. " +
    "Today's quota was not used.",
};

const finished = (run: RunInfo) => run.status === "done" || run.status === "failed";

export function Progress({ id, go }: { id: string; go: (route: Route) => void }) {
  const { value: run, error } = usePoll(
    () => api.getRun(id),
    (r) => finished(r),
    1500,
  );
  const documentId = run?.status === "done" ? run.document_id : null;
  useEffect(() => {
    if (documentId !== null) go({ page: "doc", id: documentId, runId: id });
  }, [documentId, go, id]);
  if (run === null) {
    return (
      <Page title="Starting…">
        <ErrorNote error={error} />
      </Page>
    );
  }
  if (run.status === "awaiting_cards") {
    return (
      <>
        {run.ats != null && (
          <div className="mx-auto max-w-3xl px-6 pt-6">
            <AtsMeter match={run.ats} compact />
          </div>
        )}
        <Cards runId={id} />
      </>
    );
  }
  if (run.status === "done" && run.document_id !== null) return null;
  if (run.status === "failed") {
    const code = run.error?.code ?? "internal";
    return (
      <Page title="This run didn't finish">
        <p className="mb-3 text-sm text-slate-800">
          {FAILURES[code] ?? "Something went wrong on our side. Today's quota was not used."}
        </p>
        <button
          className="text-sm underline"
          onClick={() => {
            go({ page: "home" });
          }}
        >
          Back to your resumes
        </button>
      </Page>
    );
  }
  const current = STAGES.findIndex(([stage]) => stage === run.stage);
  return (
    <Page title="Tailoring your resume">
      <ErrorNote error={error} />
      <ol className="space-y-1 text-sm">
        {STAGES.map(([stage, label], i) => (
          <li
            key={stage}
            className={i <= current ? "font-medium text-slate-900" : "text-slate-400"}
          >
            {i < current ? "✓ " : i === current ? "• " : "  "}
            {label}
          </li>
        ))}
      </ol>
      {run.ats != null && (
        <div className="mt-4">
          <AtsMeter match={run.ats} compact />
          <p className="mt-1 text-xs text-slate-500">
            Your resume as it is now. Tailoring is next.
          </p>
        </div>
      )}
    </Page>
  );
}
