import { useEffect, useState } from "react";
import { api, type Coverage, type GapNote, type StudioOp } from "../api/http";
import type { Change, StyleSpec } from "../api/types.gen";
import { Button } from "../flow/ui";
import { asText } from "./tree";
import { STYLE_COLORS, colorOp, linkStyleOp, type LinkStyle } from "./styleOps";

export function ChangesPanel({
  changes,
  send,
}: {
  changes: Change[];
  send: (ops: StudioOp[]) => void;
}) {
  const pending = changes.filter((c) => (c.status ?? "pending") === "pending");
  if (changes.length === 0) {
    return <p className="text-sm text-slate-500">No tailoring changes in this version.</p>;
  }
  return (
    <div>
      <div className="mb-2 flex items-center justify-between">
        <h3 className="font-medium">Changes ({pending.length} to review)</h3>
        <Button
          tone="plain"
          disabled={pending.length === 0}
          onClick={() => {
            send(pending.map((c) => ({ op: "accept_change", op_id: c.op_id })));
          }}
        >
          Accept all
        </Button>
      </div>
      <ul className="space-y-2">
        {changes.map((c) => (
          <li key={c.op_id} className="rounded-md border border-slate-200 p-2 text-sm">
            <p className="text-slate-500 line-through">{asText(c.before)}</p>
            <p>{asText(c.after)}</p>
            <p className="mt-1 text-xs text-slate-500">{c.reason}</p>
            {(c.status ?? "pending") === "pending" ? (
              <div className="mt-1 flex gap-2">
                <Button
                  onClick={() => {
                    send([{ op: "accept_change", op_id: c.op_id }]);
                  }}
                >
                  Keep
                </Button>
                <Button
                  tone="plain"
                  onClick={() => {
                    send([{ op: "reject_change", op_id: c.op_id }]);
                  }}
                >
                  Undo this change
                </Button>
              </div>
            ) : (
              <p className="mt-1 text-xs font-medium">
                {c.status === "accepted" ? "Kept" : "Undone"}
              </p>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

export function GapPanel({ coverage, note }: { coverage: Coverage | null; note: GapNote | null }) {
  if (coverage === null || note === null) return null;
  const over = (coverage.over_pages ?? 0) > 0;
  return (
    <div className="text-sm">
      <h3 className="mb-1 font-medium">How well it fits the job</h3>
      <p>
        {coverage.must_met} of {coverage.must_total} must-haves shown
        {coverage.nice_total > 0 &&
          `, ${String(coverage.nice_met)} of ${String(coverage.nice_total)} nice-to-haves`}
        .
      </p>
      {over && (
        <p className="text-amber-800">It runs {coverage.over_pages} page(s) over the original.</p>
      )}
      {(["must", "nice", "skipped"] as const).map((key) =>
        note[key].length === 0 ? null : (
          <details key={key} className="mt-2">
            <summary>
              {key === "must"
                ? "Must-haves your resume doesn't show"
                : key === "nice"
                  ? "Nice-to-haves not shown"
                  : "Skipped or answered no"}
            </summary>
            <ul className="list-disc pl-5">
              {note[key].map((line) => (
                <li key={line.requirement}>
                  {line.requirement}
                  {line.suggestion !== undefined && (
                    <span className="text-slate-500"> ({line.suggestion})</span>
                  )}
                </li>
              ))}
            </ul>
          </details>
        ),
      )}
      <p className="mt-2 text-xs text-slate-500">This note never appears on your resume.</p>
    </div>
  );
}

const FONTS: [string, string][] = [
  ["latin-modern-roman", "Latin Modern (classic)"],
  ["liberation-serif", "Liberation Serif (Times-like)"],
  ["liberation-sans", "Liberation Sans (Arial-like)"],
  ["carlito", "Carlito (Calibri-like)"],
];
const SPACING: Record<
  string,
  { line_spread: number; section_gap_pt: number; entry_gap_pt: number }
> = {
  compact: { line_spread: 0.95, section_gap_pt: 4, entry_gap_pt: 2 },
  normal: { line_spread: 1, section_gap_pt: 6, entry_gap_pt: 3 },
  relaxed: { line_spread: 1.1, section_gap_pt: 10, entry_gap_pt: 5 },
};

/** A slider that sends its value when the user lets go (mouse or keyboard). */
function Slider({
  label,
  value,
  min,
  max,
  step = 0.5,
  disabled,
  onSet,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  step?: number;
  disabled: boolean;
  onSet: (value: number) => void;
}) {
  const commit = (e: { currentTarget: HTMLInputElement }) => {
    const v = Number(e.currentTarget.value);
    if (v !== value) onSet(v);
  };
  return (
    <label className="block">
      {label} ({value} pt)
      <input
        key={value}
        type="range"
        aria-label={label}
        min={min}
        max={max}
        step={step}
        disabled={disabled}
        className="block w-full"
        defaultValue={value}
        onMouseUp={commit}
        onKeyUp={commit}
        onBlur={commit}
      />
    </label>
  );
}

/** Font, base size, margins, spacing, template. Nothing else (REVISED.md §7). */
function Swatches({
  label,
  current,
  disabled,
  onPick,
}: {
  label: string;
  current: string;
  disabled: boolean;
  onPick: (hex: string) => void;
}) {
  return (
    <fieldset>
      <legend>{label}</legend>
      <div className="mt-1 flex flex-wrap gap-1.5">
        {STYLE_COLORS.map(([name, hex]) => {
          const on = current.toLowerCase() === hex.toLowerCase();
          return (
            <button
              key={name}
              type="button"
              aria-label={`${label}: ${name}`}
              aria-pressed={on}
              title={name}
              disabled={disabled}
              className={`h-5 w-5 rounded-full border border-slate-300 ${on ? "ring-2 ring-indigo-500 ring-offset-1" : ""}`}
              style={{ backgroundColor: hex }}
              onClick={() => {
                if (!on) onPick(hex);
              }}
            />
          );
        })}
      </div>
    </fieldset>
  );
}

export function StylePanel({
  style,
  send,
  disabled,
}: {
  style: StyleSpec;
  send: (ops: StudioOp[]) => void;
  disabled: boolean;
}) {
  const margin = style.page.margins_pt.left;
  const fontOp = (family: string): StudioOp => ({
    op: "set_style",
    style: { fonts: { body: { family }, heading: { family }, name: { family } } },
  });
  return (
    <div className="space-y-3 text-sm">
      <label className="block">
        Font
        <select
          className="mt-1 block w-full rounded border border-slate-300 p-1"
          disabled={disabled}
          value={style.fonts.body.family}
          onChange={(e) => {
            send([fontOp(e.target.value)]);
          }}
        >
          {FONTS.map(([id, label]) => (
            <option key={id} value={id}>
              {label}
            </option>
          ))}
        </select>
      </label>
      <label className="block">
        Text size ({style.fonts.base_size_pt} pt)
        <input
          type="range"
          min={9}
          max={12}
          step={0.5}
          disabled={disabled}
          className="block w-full"
          defaultValue={style.fonts.base_size_pt}
          onMouseUp={(e) => {
            send([
              {
                op: "set_style",
                style: { fonts: { base_size_pt: Number(e.currentTarget.value) } },
              },
            ]);
          }}
          onKeyUp={(e) => {
            send([
              {
                op: "set_style",
                style: { fonts: { base_size_pt: Number(e.currentTarget.value) } },
              },
            ]);
          }}
        />
      </label>
      <label className="block">
        Margins ({Math.round(margin)} pt)
        <input
          type="range"
          min={24}
          max={72}
          step={2}
          disabled={disabled}
          className="block w-full"
          defaultValue={margin}
          onMouseUp={(e) => {
            const v = Number(e.currentTarget.value);
            send([
              {
                op: "set_style",
                style: { page: { margins_pt: { top: v, bottom: v, left: v, right: v } } },
              },
            ]);
          }}
        />
      </label>
      <label className="block">
        Spacing
        <select
          className="mt-1 block w-full rounded border border-slate-300 p-1"
          disabled={disabled}
          defaultValue="normal"
          onChange={(e) => {
            send([
              { op: "set_style", style: { spacing: SPACING[e.target.value] ?? SPACING.normal } },
            ]);
          }}
        >
          <option value="compact">Compact</option>
          <option value="normal">Normal</option>
          <option value="relaxed">Relaxed</option>
        </select>
      </label>
      <fieldset className="space-y-1 rounded border border-slate-200 p-2">
        <legend className="px-1">Space (0 removes it)</legend>
        <Slider
          label="Between sections"
          value={style.spacing?.section_gap_pt ?? 6}
          min={0}
          max={24}
          disabled={disabled}
          onSet={(v) => {
            send([{ op: "set_style", style: { spacing: { section_gap_pt: v } } }]);
          }}
        />
        <Slider
          label="Under headings"
          value={style.heading?.space_after_pt ?? 3}
          min={0}
          max={24}
          disabled={disabled}
          onSet={(v) => {
            send([{ op: "set_style", style: { heading: { space_after_pt: v } } }]);
          }}
        />
        <Slider
          label="Between entries"
          value={style.spacing?.entry_gap_pt ?? 3}
          min={0}
          max={18}
          disabled={disabled}
          onSet={(v) => {
            send([{ op: "set_style", style: { spacing: { entry_gap_pt: v } } }]);
          }}
        />
        <Slider
          label="Between bullets"
          value={style.bullets?.item_sep_pt ?? 0}
          min={0}
          max={12}
          disabled={disabled}
          onSet={(v) => {
            send([{ op: "set_style", style: { bullets: { item_sep_pt: v } } }]);
          }}
        />
      </fieldset>
      <Swatches
        label="Heading colour"
        current={style.colors?.heading ?? "#000000"}
        disabled={disabled}
        onPick={(hex) => {
          send([colorOp("heading", hex)]);
        }}
      />
      <Swatches
        label="Text colour"
        current={style.colors?.text ?? "#000000"}
        disabled={disabled}
        onPick={(hex) => {
          send([colorOp("text", hex)]);
        }}
      />
      <label className="block">
        Links
        <select
          className="mt-1 block w-full rounded border border-slate-300 p-1"
          disabled={disabled}
          value={style.links?.style ?? "plain"}
          onChange={(e) => {
            send([linkStyleOp(e.target.value as LinkStyle, style)]);
          }}
        >
          <option value="plain">Plain (look like text)</option>
          <option value="underline">Underlined</option>
          <option value="colored">Coloured</option>
        </select>
      </label>
      <label className="block">
        Template
        <select
          className="mt-1 block w-full rounded border border-slate-300 p-1"
          disabled={disabled}
          value={style.adapter}
          onChange={(e) => {
            send([{ op: "set_adapter", adapter: e.target.value }]);
          }}
        >
          <option value="jakes">Jake's resume</option>
          <option value="generic">Generic</option>
        </select>
      </label>
    </div>
  );
}

/** The LaTeX of the version on screen, read-only. */
export function CodePane({ documentId, version }: { documentId: string; version: number }) {
  const [tex, setTex] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let cancelled = false;
    api.latex(documentId, version).then(
      (r) => {
        if (!cancelled) {
          setTex(r.tex);
          setFailed(false);
        }
      },
      () => {
        if (!cancelled) setFailed(true);
      },
    );
    return () => {
      cancelled = true;
    };
  }, [documentId, version]);
  if (failed) return <p className="text-sm text-red-700">The code couldn't be loaded.</p>;
  return (
    <pre className="max-h-[70vh] overflow-auto whitespace-pre-wrap rounded bg-slate-900 p-2 text-xs text-slate-100">
      {tex ?? "Loading…"}
    </pre>
  );
}
