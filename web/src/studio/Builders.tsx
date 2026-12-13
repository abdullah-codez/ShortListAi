import { Check, Plus, X } from "lucide-react";
import { useState } from "react";
import { buttonClass } from "../flow/styles";
import type { NewNode } from "../api/http";
import { ENTRY_FIELDS, filled, type EntryField } from "./entryFields";
import { linkProblem } from "./runs";

type Draft = Partial<Record<EntryField, string>>;

/** The parts of a new entry: which fields it has (the user turns each on or off) and their text,
 * plus an optional first bullet. Nothing is sent until the user creates it. */
function useEntryDraft() {
  const [on, setOn] = useState<Set<EntryField>>(new Set(["title"]));
  const [values, setValues] = useState<Draft>({});
  const [bulletOn, setBulletOn] = useState(true);
  const [bullet, setBullet] = useState("");
  const chosen: Draft = {};
  for (const key of on) chosen[key] = values[key] ?? "";
  const fields = filled(chosen);
  const link = fields.url === undefined ? null : linkProblem(fields.url);
  const runs = bulletOn && bullet.trim() !== "" ? [{ text: bullet.trim() }] : [];
  const node: NewNode = {
    kind: "entry",
    fields,
    children: runs.length > 0 ? [{ kind: "bullet", runs }] : [],
  };
  const ready = (Object.keys(fields).length > 0 || runs.length > 0) && link === null;
  const view = (
    <div className="space-y-1">
      <div role="group" aria-label="Entry parts" className="flex flex-wrap gap-1">
        {ENTRY_FIELDS.map(([key, name]) => (
          <Toggle
            key={key}
            name={name}
            on={on.has(key)}
            onToggle={() => {
              const next = new Set(on);
              if (next.has(key)) next.delete(key);
              else next.add(key);
              setOn(next);
            }}
          />
        ))}
        <Toggle
          name="Bullet"
          on={bulletOn}
          onToggle={() => {
            setBulletOn(!bulletOn);
          }}
        />
      </div>
      {ENTRY_FIELDS.filter(([key]) => on.has(key)).map(([key, name]) => (
        <input
          key={key}
          aria-label={name}
          placeholder={name}
          className="field w-full !px-2 !py-1 text-sm"
          value={values[key] ?? ""}
          onChange={(e) => {
            setValues({ ...values, [key]: e.target.value });
          }}
        />
      ))}
      {link !== null && <p className="text-xs font-semibold text-danger">{link}</p>}
      {bulletOn && (
        <input
          aria-label="First bullet"
          placeholder="Describe an accomplishment"
          className="field w-full !px-2 !py-1 text-sm"
          value={bullet}
          onChange={(e) => {
            setBullet(e.target.value);
          }}
        />
      )}
    </div>
  );
  return { node, ready, view };
}

function Toggle({ name, on, onToggle }: { name: string; on: boolean; onToggle: () => void }) {
  return (
    <button
      type="button"
      aria-pressed={on}
      className={`inline-flex items-center gap-1 rounded-full border-2 px-2 text-xs ${on ? "border-ink bg-sun font-semibold" : "border-line text-muted hover:border-ink"}`}
      onClick={onToggle}
    >
      {on ? (
        <Check aria-hidden="true" className="h-3 w-3" />
      ) : (
        <Plus aria-hidden="true" className="h-3 w-3" />
      )}
      {name}
    </button>
  );
}

function Actions({
  ready,
  label,
  onCreate,
  onCancel,
}: {
  ready: boolean;
  label: string;
  onCreate: () => void;
  onCancel: () => void;
}) {
  return (
    <div className="flex gap-2 pt-1">
      <button
        type="button"
        disabled={!ready}
        className={buttonClass("primary", "sm")}
        onClick={onCreate}
      >
        <Plus aria-hidden="true" className="h-3.5 w-3.5" />
        {label}
      </button>
      <button type="button" className={buttonClass("ghost", "sm")} onClick={onCancel}>
        <X aria-hidden="true" className="h-3.5 w-3.5" />
        Cancel
      </button>
    </div>
  );
}

/** "+ Add entry": pick the parts it has, fill them in, create. */
export function NewEntryForm({
  onCreate,
  onCancel,
}: {
  onCreate: (node: NewNode) => void;
  onCancel: () => void;
}) {
  const { node, ready, view } = useEntryDraft();
  return (
    <div className="mt-1 ml-6 rounded-lg border-2 border-ink bg-paper p-2" aria-label="New entry">
      {view}
      <Actions
        ready={ready}
        label="Add entry"
        onCreate={() => {
          onCreate(node);
        }}
        onCancel={onCancel}
      />
    </div>
  );
}

type SectionContent = "entries" | "bullets" | "lines";

/** "+ Add section": a heading and what it holds (entries with the parts the user picks, bullets,
 * or plain lines), with its first item. */
export function NewSectionForm({
  onCreate,
  onCancel,
}: {
  onCreate: (node: NewNode) => void;
  onCancel: () => void;
}) {
  const [title, setTitle] = useState("");
  const [content, setContent] = useState<SectionContent>("entries");
  const [line, setLine] = useState("");
  const entry = useEntryDraft();
  let children: NewNode[] = [];
  let ready = false;
  if (content === "entries") {
    children = [entry.node];
    ready = entry.ready;
  } else if (line.trim() !== "") {
    children = [
      { kind: content === "bullets" ? "bullet" : "paragraph", runs: [{ text: line.trim() }] },
    ];
    ready = true;
  }
  ready = ready && title.trim() !== "";
  return (
    <div
      className="mt-2 rounded-lg border-2 border-ink bg-paper p-2 text-sm"
      aria-label="New section"
    >
      <input
        aria-label="Section heading"
        placeholder="Section heading"
        className="field mb-1 w-full !px-2 !py-1 font-semibold"
        value={title}
        onChange={(e) => {
          setTitle(e.target.value);
        }}
      />
      <div role="radiogroup" aria-label="Section holds" className="mb-1 flex gap-1">
        {(
          [
            ["entries", "Entries"],
            ["bullets", "Bullets"],
            ["lines", "Plain lines"],
          ] as const
        ).map(([value, name]) => (
          <button
            key={value}
            type="button"
            role="radio"
            aria-checked={content === value}
            className={`rounded-lg border-2 px-2 text-xs ${content === value ? "border-ink bg-sun font-semibold" : "border-transparent text-muted hover:bg-sun-soft"}`}
            onClick={() => {
              setContent(value);
            }}
          >
            {name}
          </button>
        ))}
      </div>
      {content === "entries" ? (
        entry.view
      ) : (
        <input
          aria-label={content === "bullets" ? "First bullet" : "First line"}
          placeholder={content === "bullets" ? "Describe an accomplishment" : "Add a line"}
          className="field w-full !px-2 !py-1 text-sm"
          value={line}
          onChange={(e) => {
            setLine(e.target.value);
          }}
        />
      )}
      <Actions
        ready={ready}
        label="Add section"
        onCreate={() => {
          onCreate({ kind: "section", fields: { title: title.trim(), type: "custom" }, children });
        }}
        onCancel={onCancel}
      />
    </div>
  );
}
