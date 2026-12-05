import { useState } from "react";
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
          className="w-full rounded border border-slate-300 p-1 text-sm"
          value={values[key] ?? ""}
          onChange={(e) => {
            setValues({ ...values, [key]: e.target.value });
          }}
        />
      ))}
      {link !== null && <p className="text-xs text-rose-600">{link}</p>}
      {bulletOn && (
        <input
          aria-label="First bullet"
          placeholder="Describe an accomplishment"
          className="w-full rounded border border-slate-300 p-1 text-sm"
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
      className={`rounded-full border px-2 text-xs ${on ? "border-indigo-400 bg-indigo-50 text-indigo-800" : "border-slate-300 text-slate-500"}`}
      onClick={onToggle}
    >
      {on ? "✓ " : "+ "}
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
        className="rounded bg-indigo-600 px-2 py-0.5 text-xs text-white disabled:opacity-40"
        onClick={onCreate}
      >
        {label}
      </button>
      <button
        type="button"
        className="rounded px-2 py-0.5 text-xs text-slate-600 hover:bg-slate-100"
        onClick={onCancel}
      >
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
    <div className="ml-6 mt-1 rounded border border-indigo-200 p-2" aria-label="New entry">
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
    <div className="mt-2 rounded border border-indigo-200 p-2 text-sm" aria-label="New section">
      <input
        aria-label="Section heading"
        placeholder="Section heading"
        className="mb-1 w-full rounded border border-slate-300 p-1 font-semibold"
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
            className={`rounded px-2 text-xs ${content === value ? "bg-indigo-600 text-white" : "text-slate-600 hover:bg-slate-100"}`}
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
          className="w-full rounded border border-slate-300 p-1 text-sm"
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
