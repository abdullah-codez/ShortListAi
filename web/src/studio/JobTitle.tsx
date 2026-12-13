import { Check, CircleCheck } from "lucide-react";
import { useState } from "react";
import type { StudioOp } from "../api/http";
import type { Node } from "../api/types.gen";
import { Button } from "../flow/ui";
import { headlineOf } from "./headline";

/**
 * The job's title and the resume's headline (the line under the name, D-87). Title matches weigh
 * heavily in ATS ranking, so the user can put the posting's title there themselves: tailoring only
 * renames a headline when the role is clearly the same job, and never adds one.
 */
export function JobTitle({
  title,
  root,
  send,
}: {
  title: string;
  root: Node;
  send: (ops: StudioOp[]) => void;
}) {
  const headline = headlineOf(root);
  const current = headline?.fields?.text ?? "";
  const [text, setText] = useState(title);
  if (headline !== null && current.toLowerCase().includes(title.toLowerCase())) {
    return (
      <p className="flex items-start gap-1.5 text-xs font-semibold" data-testid="job-title-ok">
        <CircleCheck aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-leaf" />
        Your headline has the job&apos;s title “{title}”
      </p>
    );
  }
  const apply = () => {
    const value = text.trim();
    if (value === "") return;
    if (headline !== null) {
      send([
        { op: "edit_fields", node_id: headline.id, fields: { ...headline.fields, text: value } },
      ]);
    } else {
      send([
        {
          op: "insert",
          parent_id: "header",
          after_id: null,
          node: { kind: "contact", fields: { type: "text", text: value } },
        },
      ]);
    }
  };
  return (
    <div
      className="space-y-2 rounded-lg border-2 border-ink bg-paper p-3 text-sm shadow-hard-sm"
      data-testid="job-title"
    >
      <h3 className="font-bold">Job title</h3>
      <p className="text-xs text-muted">
        The job is “{title}”.{" "}
        {headline !== null
          ? `Your headline says “${current}”.`
          : "Your resume has no headline under your name."}{" "}
        Applicant tracking systems rank a matching title highly. Use it only if it describes you;
        keep your level (for example “Junior”).
      </p>
      <input
        aria-label="Headline"
        title="The line under your name"
        className="field w-full !py-1"
        value={text}
        onChange={(e) => {
          setText(e.target.value);
        }}
      />
      <Button tone="plain" size="sm" onClick={apply}>
        <Check aria-hidden="true" className="h-3.5 w-3.5" />
        {headline !== null ? "Set headline" : "Add headline"}
      </Button>
    </div>
  );
}
