import { Extension } from "@tiptap/core";
import Bold from "@tiptap/extension-bold";
import Document from "@tiptap/extension-document";
import Italic from "@tiptap/extension-italic";
import Link from "@tiptap/extension-link";
import Paragraph from "@tiptap/extension-paragraph";
import Text from "@tiptap/extension-text";
import { Color, TextStyle } from "@tiptap/extension-text-style";
import { Placeholder } from "@tiptap/extensions";
import Underline from "@tiptap/extension-underline";
import { EditorContent, useEditor, useEditorState, type Editor } from "@tiptap/react";
import { useRef, useState, type CSSProperties, type MouseEvent } from "react";
import type { Run } from "../api/types.gen";
import {
  PALETTE,
  SWATCH_COLORS,
  colorName,
  docToRuns,
  linkProblem,
  mergeRuns,
  runsEqual,
  runsToDoc,
  type PaletteColor,
} from "./runs";

/** Runs as the page shows them: bold, italic, underline, colour; a link is dotted, not clickable. */
export function RunsView({ runs, muted = false }: { runs: readonly Run[]; muted?: boolean }) {
  return (
    <>
      {mergeRuns(runs).map((run, i) => {
        const style: CSSProperties = {};
        if (run.bold === true) style.fontWeight = 600;
        if (run.italic === true) style.fontStyle = "italic";
        const lines = [run.underline === true ? "underline" : "", muted ? "line-through" : ""];
        const deco = lines.filter((x) => x !== "").join(" ");
        if (deco !== "") style.textDecorationLine = deco;
        if (run.color !== undefined && run.color !== null && !muted)
          style.color = PALETTE[run.color];
        const hasUrl = run.url !== undefined && run.url !== null;
        return (
          <span
            key={i}
            style={style}
            title={hasUrl ? (run.url ?? undefined) : undefined}
            className={hasUrl ? "border-b border-dotted border-indigo-400" : undefined}
          >
            {run.text}
          </span>
        );
      })}
    </>
  );
}

/** Enter saves, Escape cancels: a bullet is one line. */
// Editors that already saved or cancelled: Enter, then the blur as the editor goes, mustn't save twice.
const finished = new WeakSet<Editor>();

function keys(onSave: (editor: Editor) => void, onCancel: (editor: Editor) => void) {
  return Extension.create({
    name: "saveKeys",
    addKeyboardShortcuts() {
      return {
        Enter: () => {
          onSave(this.editor);
          return true;
        },
        "Shift-Enter": () => true,
        Escape: () => {
          onCancel(this.editor);
          return true;
        },
      };
    },
  });
}

/** Click to edit a bullet or paragraph with marks. Saves runs only when they changed. */
export function RichText({
  label,
  runs,
  muted = false,
  onSave,
}: {
  label: string;
  runs: readonly Run[];
  muted?: boolean;
  onSave: (runs: Run[]) => void;
}) {
  const [editing, setEditing] = useState(false);
  if (!editing) {
    const empty = runs.every((r) => r.text === "");
    return (
      <button
        className={`block w-full text-left ${muted ? "text-slate-400" : ""}`}
        aria-label={`Edit ${label}`}
        onClick={() => {
          setEditing(true);
        }}
      >
        {empty ? (
          <span className="text-slate-400">({label})</span>
        ) : (
          <RunsView runs={runs} muted={muted} />
        )}
      </button>
    );
  }
  return (
    <RunEditor
      label={label}
      runs={runs}
      onDone={(next) => {
        setEditing(false);
        if (next !== null && next.some((r) => r.text.trim() !== "") && !runsEqual(next, runs)) {
          onSave(next);
        }
      }}
    />
  );
}

/** The open editor: `onDone` gets the runs on save, or null on cancel. */
export function RunEditor({
  label,
  runs,
  placeholder,
  onDone,
}: {
  label: string;
  runs: readonly Run[];
  placeholder?: string;
  onDone: (runs: Run[] | null) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const finish = (save: boolean, editor: Editor) => {
    if (finished.has(editor)) return;
    finished.add(editor);
    onDone(save ? docToRuns(editor.getJSON()) : null);
  };
  const editor = useEditor({
    extensions: [
      Document.extend({ content: "paragraph" }),
      Paragraph,
      Text,
      Bold,
      Italic,
      Underline,
      TextStyle,
      Color,
      Link.configure({ openOnClick: false, autolink: false, linkOnPaste: false }),
      Placeholder.configure({ placeholder: placeholder ?? "" }),
      keys(
        (e) => {
          finish(true, e);
        },
        (e) => {
          finish(false, e);
        },
      ),
    ],
    content: runsToDoc(runs),
    autofocus: "end",
    editorProps: { attributes: { "aria-label": label, role: "textbox", class: "outline-none" } },
    onBlur: ({ editor: e, event }) => {
      // Moving to the toolbar (or its link box) isn't leaving the editor.
      const next = event.relatedTarget;
      if (next instanceof globalThis.Node && box.current?.contains(next) === true) return;
      finish(true, e);
    },
  });
  return (
    <div ref={box} className="rounded border border-indigo-400 p-1">
      <Toolbar
        editor={editor}
        inside={(n) => n instanceof globalThis.Node && box.current?.contains(n) === true}
        onLeave={() => {
          finish(true, editor);
        }}
      />
      <EditorContent editor={editor} className="text-sm" />
    </div>
  );
}

const SWATCHES: readonly PaletteColor[] = SWATCH_COLORS;

function Toolbar({
  editor,
  inside,
  onLeave,
}: {
  editor: Editor;
  inside: (node: EventTarget | null) => boolean;
  onLeave: () => void;
}) {
  const state = useEditorState({
    editor,
    selector: ({ editor: e }) => ({
      bold: e.isActive("bold"),
      italic: e.isActive("italic"),
      underline: e.isActive("underline"),
      link: e.isActive("link"),
      href: e.getAttributes("link").href as unknown,
      color: colorName(e.getAttributes("textStyle").color),
      empty: e.state.selection.empty,
    }),
  });
  const [linkDraft, setLinkDraft] = useState<string | null>(null);
  const problem = linkDraft === null ? null : linkProblem(linkDraft);
  // Keep the editor's selection: a toolbar press must not move focus out of the text.
  const keep = (e: MouseEvent) => {
    e.preventDefault();
  };
  const markButton = (
    name: string,
    active: boolean,
    text: string,
    run: () => void,
    cls: string,
    disabled = false,
  ) => (
    <button
      type="button"
      aria-label={name}
      aria-pressed={active}
      disabled={disabled}
      title={disabled ? "Select some text first" : undefined}
      className={`h-6 min-w-6 disabled:opacity-40 rounded px-1 text-xs ${cls} ${active ? "bg-indigo-100 text-indigo-800" : "text-slate-600 hover:bg-slate-100"}`}
      onMouseDown={keep}
      onClick={run}
    >
      {text}
    </button>
  );
  return (
    <div
      className="mb-1 flex flex-wrap items-center gap-1 border-b border-slate-100 pb-1"
      role="toolbar"
      aria-label="Formatting"
    >
      {markButton(
        "Bold",
        state.bold,
        "B",
        () => editor.chain().focus().toggleBold().run(),
        "font-bold",
      )}
      {markButton(
        "Italic",
        state.italic,
        "I",
        () => editor.chain().focus().toggleItalic().run(),
        "italic",
      )}
      {markButton(
        "Underline",
        state.underline,
        "U",
        () => editor.chain().focus().toggleUnderline().run(),
        "underline",
      )}
      {markButton(
        "Link",
        state.link,
        "Link",
        () => {
          setLinkDraft(typeof state.href === "string" ? state.href : "");
        },
        "",
        state.empty && !state.link,
      )}
      <button
        type="button"
        aria-label="Subtitle"
        aria-pressed={state.color === "subtitle"}
        title="Subtitle: light gray"
        className={`h-6 rounded px-1 text-xs ${state.color === "subtitle" ? "bg-indigo-100 text-indigo-800" : "text-[#666666] hover:bg-slate-100"}`}
        onMouseDown={keep}
        onClick={() =>
          state.color === "subtitle"
            ? editor.chain().focus().unsetColor().run()
            : editor.chain().focus().setColor(PALETTE.subtitle).run()
        }
      >
        Subtitle
      </button>
      <span className="mx-1 h-4 w-px bg-slate-200" />
      <button
        type="button"
        aria-label="Default colour"
        aria-pressed={state.color === null}
        title="Default colour"
        className={`h-4 w-4 rounded-full border border-slate-400 bg-white ${state.color === null ? "ring-2 ring-indigo-400" : ""}`}
        onMouseDown={keep}
        onClick={() => editor.chain().focus().unsetColor().run()}
      />
      {SWATCHES.map((name) => (
        <button
          key={name}
          type="button"
          aria-label={`Colour ${name}`}
          aria-pressed={state.color === name}
          title={name}
          className={`h-4 w-4 rounded-full ${state.color === name ? "ring-2 ring-indigo-400" : ""}`}
          style={{ backgroundColor: PALETTE[name] }}
          onMouseDown={keep}
          onClick={() => editor.chain().focus().setColor(PALETTE[name]).run()}
        />
      ))}
      {linkDraft !== null && (
        <div className="mt-1 flex w-full items-center gap-1">
          <input
            autoFocus
            aria-label="Link address"
            placeholder="https://… or name@example.com"
            className="min-w-0 flex-1 rounded border border-slate-300 px-1 text-xs"
            value={linkDraft}
            onChange={(e) => {
              setLinkDraft(e.target.value);
            }}
            onBlur={(e) => {
              if (inside(e.relatedTarget)) return;
              onLeave();
            }}
            onKeyDown={(e) => {
              if (e.key === "Escape") {
                setLinkDraft(null);
                editor.commands.focus();
              }
              if (e.key === "Enter" && problem === null) {
                e.preventDefault();
                editor
                  .chain()
                  .focus()
                  .extendMarkRange("link")
                  .setLink({ href: linkDraft.trim() })
                  .run();
                setLinkDraft(null);
              }
            }}
          />
          <button
            type="button"
            className="rounded bg-indigo-600 px-2 text-xs text-white disabled:opacity-40"
            disabled={problem !== null}
            onMouseDown={keep}
            onClick={() => {
              editor
                .chain()
                .focus()
                .extendMarkRange("link")
                .setLink({ href: linkDraft.trim() })
                .run();
              setLinkDraft(null);
            }}
          >
            Apply
          </button>
          {state.link && (
            <button
              type="button"
              className="rounded px-2 text-xs text-slate-600 hover:bg-slate-100"
              onMouseDown={keep}
              onClick={() => {
                editor.chain().focus().extendMarkRange("link").unsetLink().run();
                setLinkDraft(null);
              }}
            >
              Remove
            </button>
          )}
          {problem !== null && linkDraft.trim() !== "" && (
            <span className="text-xs text-rose-600">{problem}</span>
          )}
        </div>
      )}
    </div>
  );
}
