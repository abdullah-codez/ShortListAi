import { useState } from "react";
import { api } from "../api/http";
import type { Route } from "../state/route";
import { Button, ErrorNote, Page } from "./ui";

const JD_MAX = 12000;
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
    <Page title="Which job is this for?">
      <ErrorNote error={error} />
      <label className="mb-1 block text-sm font-medium" htmlFor="jd">
        Paste the job description
      </label>
      <textarea
        id="jd"
        className="mb-1 h-56 w-full rounded-md border border-slate-300 p-2 text-sm"
        value={jd}
        onChange={(e) => {
          setJd(e.target.value);
        }}
      />
      <p className="mb-4 text-xs text-slate-500">
        {jd.length.toLocaleString()} / {JD_MAX.toLocaleString()} characters
      </p>
      <label className="mb-1 block text-sm font-medium" htmlFor="context">
        Anything the resume doesn't show? (optional)
      </label>
      <textarea
        id="context"
        placeholder="e.g. I built a small LangGraph agent last month. I've used Docker for two years at a side job."
        className="mb-1 h-28 w-full rounded-md border border-slate-300 p-2 text-sm"
        value={context}
        onChange={(e) => {
          setContext(e.target.value);
        }}
      />
      <p className="mb-4 text-xs text-slate-500">
        Only what you write here, and your answers, can be added beyond your resume.
      </p>
      <Button disabled={!valid || busy} onClick={() => void submit()}>
        {busy ? "Starting…" : "Tailor my resume"}
      </Button>
    </Page>
  );
}
