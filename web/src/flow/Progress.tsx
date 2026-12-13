import { ArrowLeft, Check, Circle, CircleDot } from "lucide-react";
import { useEffect } from "react";
import { api, type RunInfo } from "../api/http";
import { usePoll } from "../state/usePoll";
import type { Route } from "../state/route";
import { AtsMeter } from "./AtsMeter";
import { Cards } from "./Cards";
import { Button, Card, ErrorNote, Notice, Page, Skeleton } from "./ui";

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
      <Page step={3} title="Starting…">
        <ErrorNote error={error} />
        <Skeleton />
      </Page>
    );
  }
  if (run.status === "awaiting_cards") {
    return (
      <Cards runId={id}>
        {run.ats != null && (
          <div className="mt-6">
            <AtsMeter match={run.ats} compact />
          </div>
        )}
      </Cards>
    );
  }
  if (run.status === "done" && run.document_id !== null) return null;
  if (run.status === "failed") {
    const code = run.error?.code ?? "internal";
    return (
      <Page step={3} title="This run didn't finish">
        <Notice tone="danger" className="mb-4">
          {FAILURES[code] ?? "Something went wrong on our side. Today's quota was not used."}
        </Notice>
        <Button
          onClick={() => {
            go({ page: "home" });
          }}
        >
          <ArrowLeft aria-hidden="true" className="h-4 w-4" />
          Back to your resumes
        </Button>
      </Page>
    );
  }
  const current = STAGES.findIndex(([stage]) => stage === run.stage);
  return (
    <Page
      step={3}
      title="Tailoring your resume"
      lead="This takes a little while. We may have a few questions for you."
    >
      <ErrorNote error={error} />
      <Card>
        <ol className="space-y-2 text-sm">
          {STAGES.map(([stage, label], i) => {
            const Icon = i < current ? Check : i === current ? CircleDot : Circle;
            return (
              <li
                key={stage}
                aria-current={i === current ? "step" : undefined}
                className={`flex items-center gap-2 ${i <= current ? "font-semibold" : "text-muted"}`}
              >
                <Icon
                  aria-hidden="true"
                  className={`h-4 w-4 shrink-0 ${i < current ? "text-leaf" : ""}`}
                />
                {label}
                {i < current && <span className="sr-only"> (done)</span>}
                {i === current && <span className="text-xs font-normal text-muted">(now)</span>}
              </li>
            );
          })}
        </ol>
      </Card>
      {run.ats != null && (
        <div className="mt-6">
          <AtsMeter match={run.ats} compact />
          <p className="mt-2 text-xs text-muted">Your resume as it is now. Tailoring is next.</p>
        </div>
      )}
    </Page>
  );
}
