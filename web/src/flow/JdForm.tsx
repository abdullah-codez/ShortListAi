import { ArrowRight } from "lucide-react";
import { useState } from "react";
import { api } from "../api/http";
import type { Route } from "../state/route";
import { Button, Card, ErrorNote, Page } from "./ui";

const JD_MAX = 20000;
const CONTEXT_MAX = 8000;

export function JdForm({ id, go }: { id: string; go: (route: Route) => void }) {
  const [jd, setJd] = useState("");
  const [context, setContext] = useState("");
  const [error, setError] = useState<Error | null>(null);
  const [busy, setBusy] = useState(false);
  const valid = jd.trim().length >= 20 && jd.length <= JD_MAX && context.length <= CONTEXT_MAX;

  const submit = async () => {
    setBusy(true);
    try {
      const { run_id } = await api.createRun(id, jd, context);
      go({ page: "run", id: run_id });
    } catch (caught) {
      setError(caught instanceof Error ? caught : new Error(String(caught)));
      setBusy(false);
    }
  };

  return (
    <Page
      step={2}
      title="Which job is this for?"
      lead="Paste the whole posting. The closer it is to the real text, the better the match."
    >
      <ErrorNote error={error} />
      <Card>
        <label className="mb-1 block text-sm font-semibold" htmlFor="jd">
          Paste the job description
        </label>
        <textarea
          id="jd"
          aria-describedby="jd-help"
          className="field h-60 w-full text-sm"
          value={jd}
          onChange={(e) => {
            setJd(e.target.value);
          }}
        />
        <p id="jd-help" className="mb-5 flex flex-wrap justify-between gap-2 text-xs text-muted">
          <span>At least 20 characters.</span>
          <span className={jd.length > JD_MAX ? "font-semibold text-danger" : ""}>
            {jd.length.toLocaleString()} / {JD_MAX.toLocaleString()} characters
            {jd.length > JD_MAX && " (too long)"}
          </span>
        </p>
        <label className="mb-1 block text-sm font-semibold" htmlFor="context">
          Anything the resume doesn&apos;t show? (optional)
        </label>
        <textarea
          id="context"
          aria-describedby="context-help"
          placeholder="e.g. I built a small LangGraph agent last month. I've used Docker for two years at a side job."
          className="field h-28 w-full text-sm"
          value={context}
          onChange={(e) => {
            setContext(e.target.value);
          }}
        />
        <p id="context-help" className="mb-5 text-xs text-muted">
          Only what you write here, and your answers, can be added beyond your resume.
          {context.length > CONTEXT_MAX && (
            <span className="font-semibold text-danger">
              {" "}
              Too long: keep it under {CONTEXT_MAX.toLocaleString()} characters.
            </span>
          )}
        </p>
        <Button disabled={!valid || busy} onClick={() => void submit()}>
          {busy ? "Starting…" : "Tailor my resume"}
          <ArrowRight aria-hidden="true" className="h-4 w-4" />
        </Button>
      </Card>
    </Page>
  );
}
