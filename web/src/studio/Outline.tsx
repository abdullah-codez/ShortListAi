import { DndContext, closestCenter, type DragEndEvent } from "@dnd-kit/core";
import { SortableContext, useSortable, verticalListSortingStrategy } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import {
  ArrowUpToLine,
  Eye as EyeOpen,
  EyeOff,
  GripVertical,
  Link2,
  List,
  ListOrdered,
  Plus,
  Trash2,
} from "lucide-react";
import { useState, type ReactNode } from "react";
import type { StudioOp } from "../api/http";
import type { FieldStyle, Node } from "../api/types.gen";
import { ADD_BUTTON, ICON_BUTTON } from "../flow/styles";
import { FieldStyleBar } from "./FieldStyleBar";
import { fieldCss } from "./fieldStyle";
import { NewEntryForm, NewSectionForm } from "./Builders";
import { ENTRY_FIELDS, fieldName, mergeUp } from "./entryFields";
import { autoTarget } from "./links";
import { RichText, RunEditor } from "./RichText";
import { linkProblem } from "./runs";
import { labelOf, moveTarget } from "./tree";

interface Ctx {
  selected: string | null;
  select: (id: string) => void;
  send: (ops: StudioOp[]) => void;
}

/** The document as an outline: drag to reorder, click text to edit, eye to hide or show. */
export function Outline({ root, ...ctx }: { root: Node } & Ctx) {
  const sections = (root.children ?? []).filter((n) => n.kind === "section");
  const [adding, setAdding] = useState(false);
  return (
    <div className="text-sm">
      {root.children?.map((top) =>
        top.kind === "header" ? <HeaderBlock key={top.id} node={top} {...ctx} /> : null,
      )}
      <Sortable parent={root} nodes={sections} send={ctx.send}>
        {(node) => <Section node={node} {...ctx} />}
      </Sortable>
      {adding ? (
        <NewSectionForm
          onCancel={() => {
            setAdding(false);
          }}
          onCreate={(node) => {
            setAdding(false);
            const after = sections.at(-1)?.id ?? root.children?.at(-1)?.id ?? null;
            ctx.send([{ op: "insert", parent_id: root.id, after_id: after, node }]);
          }}
        />
      ) : (
        <button
          className={`${ADD_BUTTON} mt-1`}
          onClick={() => {
            setAdding(true);
          }}
        >
          <Plus aria-hidden="true" className="h-3.5 w-3.5" />
          Add section
        </button>
      )}
    </div>
  );
}

/** A bin button that asks before it deletes (Undo brings the node back; hide keeps it). */
function DeleteButton({
  node,
  what,
  send,
}: {
  node: Node;
  what: string;
  send: (ops: StudioOp[]) => void;
}) {
  const [confirming, setConfirming] = useState(false);
  if (!confirming) {
    return (
      <button
        aria-label={`Delete ${what}`}
        title={`Delete this ${what} (Undo brings it back; hide keeps it)`}
        className={`${ICON_BUTTON} hover:!bg-coral-soft hover:!text-danger`}
        onClick={() => {
          setConfirming(true);
        }}
      >
        <Trash2 aria-hidden="true" className="h-3.5 w-3.5" />
      </button>
    );
  }
  return (
    <span className="flex shrink-0 items-center gap-1 text-xs">
      Delete?
      <button
        className="rounded-md border-2 border-ink bg-coral px-1.5 font-semibold"
        onClick={() => {
          setConfirming(false);
          send([{ op: "delete", node_id: node.id }]);
        }}
      >
        Yes
      </button>
      <button
        className="rounded-md border-2 border-transparent px-1.5 hover:bg-sun-soft"
        onClick={() => {
          setConfirming(false);
        }}
      >
        No
      </button>
    </span>
  );
}

function Sortable({
  parent,
  nodes,
  send,
  children,
}: {
  parent: Node;
  nodes: Node[];
  send: (ops: StudioOp[]) => void;
  children: (node: Node) => ReactNode;
}) {
  const ids = nodes.map((n) => n.id);
  const onDragEnd = (event: DragEndEvent) => {
    const { active, over } = event;
    if (over === null) return;
    const target = moveTarget(ids, String(active.id), String(over.id));
    if (target !== null) {
      send([
        { op: "move", node_id: String(active.id), parent_id: parent.id, after_id: target.after_id },
      ]);
    }
  };
  return (
    <DndContext collisionDetection={closestCenter} onDragEnd={onDragEnd}>
      <SortableContext items={ids} strategy={verticalListSortingStrategy}>
        {nodes.map((node) => (
          <SortableItem key={node.id} id={node.id}>
            {children(node)}
          </SortableItem>
        ))}
      </SortableContext>
    </DndContext>
  );
}

function SortableItem({ id, children }: { id: string; children: ReactNode }) {
  const { attributes, listeners, setNodeRef, transform, transition, setActivatorNodeRef } =
    useSortable({ id });
  return (
    <div
      ref={setNodeRef}
      style={{ transform: CSS.Transform.toString(transform), transition }}
      className="flex gap-1"
    >
      <button
        ref={setActivatorNodeRef}
        aria-label="Drag to reorder"
        title="Drag to reorder (keyboard: Space, then arrow keys)"
        className="h-7 shrink-0 cursor-grab touch-none rounded-md text-muted select-none hover:bg-sun-soft hover:text-ink"
        {...attributes}
        {...listeners}
      >
        <GripVertical aria-hidden="true" className="h-4 w-4" />
      </button>
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  );
}

/** The style props for one text field: its saved style, and the op that changes it. */
function styleOf(node: Node, key: string, send: (ops: StudioOp[]) => void) {
  return {
    fieldStyle: node.field_styles?.[key],
    onStyle: (style: FieldStyle) => {
      send([{ op: "edit_fields", node_id: node.id, styles: { [key]: style } }]);
    },
  };
}

function Eye({ node, send }: { node: Node; send: (ops: StudioOp[]) => void }) {
  const hidden = node.hidden === true;
  return (
    <button
      aria-label={hidden ? "Show" : "Hide"}
      title={hidden ? "Show on the page" : "Hide from the page"}
      className={ICON_BUTTON}
      onClick={() => {
        send([{ op: hidden ? "unhide" : "hide", node_id: node.id }]);
      }}
    >
      {hidden ? (
        <EyeOff aria-hidden="true" className="h-3.5 w-3.5" />
      ) : (
        <EyeOpen aria-hidden="true" className="h-3.5 w-3.5" />
      )}
    </button>
  );
}

function Section({ node, ...ctx }: { node: Node } & Ctx) {
  const entries = (node.children ?? []).filter(
    (c) =>
      c.kind === "entry" ||
      c.kind === "skills_row" ||
      c.kind === "paragraph" ||
      c.kind === "bullet",
  );
  const direct = entries.filter((c) => c.kind === "bullet");
  const lines = entries.filter((c) => c.kind === "paragraph");
  const items = entries.filter((c) => c.kind === "entry");
  const [addingEntry, setAddingEntry] = useState(false);
  const takesEntries = node.fields?.type !== "skills" && (items.length > 0 || entries.length === 0);
  return (
    <section
      className={`mb-3 rounded-lg border-2 bg-paper p-2 ${ctx.selected === node.id ? "border-sea shadow-[3px_3px_0_var(--color-sea)]" : "border-ink"}`}
    >
      <div className="mb-1 flex items-center justify-between">
        <h3
          className="min-w-0 flex-1 font-bold tracking-wide uppercase"
          onClick={() => {
            ctx.select(node.id);
          }}
        >
          <FieldEditor
            label="heading"
            value={node.fields?.title ?? labelOf(node)}
            muted={node.hidden === true}
            onSave={(title) => {
              ctx.send([{ op: "edit_fields", node_id: node.id, fields: { title } }]);
            }}
            {...styleOf(node, "title", ctx.send)}
          />
        </h3>
        <div className="flex items-center">
          {direct.length > 0 && <ListToggle node={node} send={ctx.send} />}
          <DeleteButton node={node} what="section" send={ctx.send} />
          <Eye node={node} send={ctx.send} />
        </div>
      </div>
      <Sortable parent={node} nodes={entries} send={ctx.send}>
        {(child) =>
          child.kind === "entry" ? (
            <Entry node={child} above={entryAbove(entries, child)} {...ctx} />
          ) : child.kind === "skills_row" ? (
            <SkillsRow node={child} {...ctx} />
          ) : (
            <TextLine node={child} {...ctx} />
          )
        }
      </Sortable>
      {direct.length > 0 && (
        <AddBullet parent={node} after={direct.at(-1)?.id ?? null} send={ctx.send} />
      )}
      {lines.length > 0 && (
        <AddBullet
          parent={node}
          after={lines.at(-1)?.id ?? null}
          send={ctx.send}
          kind="paragraph"
        />
      )}
      {takesEntries &&
        (addingEntry ? (
          <NewEntryForm
            onCancel={() => {
              setAddingEntry(false);
            }}
            onCreate={(entry) => {
              setAddingEntry(false);
              const after = items.at(-1)?.id ?? entries.at(-1)?.id ?? null;
              ctx.send([{ op: "insert", parent_id: node.id, after_id: after, node: entry }]);
            }}
          />
        ) : (
          <button
            className={`${ADD_BUTTON} mt-1 ml-6`}
            onClick={() => {
              setAddingEntry(true);
            }}
          >
            <Plus aria-hidden="true" className="h-3.5 w-3.5" />
            Add entry
          </button>
        ))}
    </section>
  );
}

/** The entry right above `child` among a section's children, if the one above is an entry. */
function entryAbove(siblings: Node[], child: Node): Node | null {
  const k = siblings.findIndex((c) => c.id === child.id);
  const above = k > 0 ? siblings[k - 1] : undefined;
  return above?.kind === "entry" ? above : null;
}

function Entry({ node, above, ...ctx }: { node: Node; above: Node | null } & Ctx) {
  const fields = node.fields ?? {};
  const bullets = (node.children ?? []).filter((c) => c.kind === "bullet");
  const missing = ENTRY_FIELDS.filter(([key]) => fields[key] === undefined);
  const [adding, setAdding] = useState<string | null>(null);
  return (
    <div className={`mb-2 rounded-lg p-1 ${ctx.selected === node.id ? "bg-sea-soft" : ""}`}>
      <div className="flex items-start justify-between gap-2">
        <div
          className="min-w-0 flex-1"
          onClick={() => {
            ctx.select(node.id);
          }}
        >
          {ENTRY_FIELDS.map(([key]) =>
            fields[key] === undefined && adding !== key ? null : (
              <FieldEditor
                key={key}
                label={key}
                value={fields[key] ?? ""}
                open={adding === key}
                allowEmpty
                empty={`(${fieldName(key)}: empty removes it)`}
                small={key === "url"}
                {...(key === "url" ? { check: linkProblem } : {})}
                onSave={(value) => {
                  ctx.send([{ op: "edit_fields", node_id: node.id, fields: { [key]: value } }]);
                }}
                onClose={() => {
                  setAdding(null);
                }}
                strong={key === "title"}
                {...(key === "url" ? {} : styleOf(node, key, ctx.send))}
              />
            ),
          )}
          {missing.length > 0 && adding === null && (
            <select
              aria-label="Add a field"
              className="mt-0.5 rounded-lg border-2 border-dashed border-line bg-paper px-1 text-xs font-semibold"
              value=""
              onClick={(e) => {
                e.stopPropagation();
              }}
              onChange={(e) => {
                setAdding(e.target.value);
              }}
            >
              <option value="">Add field…</option>
              {missing.map(([key, name]) => (
                <option key={key} value={key}>
                  {name}
                </option>
              ))}
            </select>
          )}
        </div>
        <div className="flex items-center">
          {bullets.length > 0 && <ListToggle node={node} send={ctx.send} />}
          {above !== null && (
            <button
              aria-label="Merge into the entry above"
              title="Merge into the entry above (its bullets move up; its text joins the same fields)"
              className={ICON_BUTTON}
              onClick={() => {
                ctx.send(mergeUp(node, above));
              }}
            >
              <ArrowUpToLine aria-hidden="true" className="h-3.5 w-3.5" />
            </button>
          )}
          <DeleteButton node={node} what="entry" send={ctx.send} />
          <Eye node={node} send={ctx.send} />
        </div>
      </div>
      <Sortable parent={node} nodes={bullets} send={ctx.send}>
        {(b) => <TextLine node={b} {...ctx} />}
      </Sortable>
      <AddBullet parent={node} after={bullets.at(-1)?.id ?? null} send={ctx.send} />
    </div>
  );
}

function TextLine({ node, selected, select, send }: { node: Node } & Ctx) {
  const hidden = node.hidden === true;
  return (
    <div
      // While the editor is open the dot and buttons step aside to give it the width.
      className={`flex items-start gap-1 rounded-lg p-0.5 has-[.ProseMirror]:[&>:not([data-line])]:hidden ${selected === node.id ? "bg-sea-soft" : ""}`}
    >
      <span className="w-2 shrink-0 pt-1 text-muted">{node.kind === "bullet" ? "•" : ""}</span>
      <div
        data-line
        className="min-w-0 flex-1"
        onClick={() => {
          select(node.id);
        }}
      >
        <RichText
          label="text"
          runs={node.runs ?? []}
          muted={hidden}
          onSave={(runs) => {
            send([{ op: "edit_runs", node_id: node.id, runs }]);
          }}
        />
      </div>
      <DeleteButton node={node} what={node.kind === "bullet" ? "bullet" : "line"} send={send} />
      <Eye node={node} send={send} />
    </div>
  );
}

/** Bullets or numbers for a node's own bullets (`fields.list`). */
function ListToggle({ node, send }: { node: Node; send: (ops: StudioOp[]) => void }) {
  const numbered = node.fields?.list === "number";
  return (
    <button
      aria-label={numbered ? "Use bullets" : "Number the bullets"}
      title={numbered ? "Use bullets" : "Number the bullets"}
      className={ICON_BUTTON}
      onClick={() => {
        send([{ op: "edit_fields", node_id: node.id, fields: { list: numbered ? "" : "number" } }]);
      }}
    >
      {numbered ? (
        <ListOrdered aria-hidden="true" className="h-3.5 w-3.5" />
      ) : (
        <List aria-hidden="true" className="h-3.5 w-3.5" />
      )}
    </button>
  );
}

/** "Add bullet" (or "Add line" for a section of plain lines): the insert goes to the server
 * only once the user saves some text. */
function AddBullet({
  parent,
  after,
  send,
  kind = "bullet",
}: {
  parent: Node;
  after: string | null;
  send: (ops: StudioOp[]) => void;
  kind?: "bullet" | "paragraph";
}) {
  const what = kind === "bullet" ? "bullet" : "line";
  const [open, setOpen] = useState(false);
  if (!open) {
    return (
      <button
        className={`${ADD_BUTTON} mt-1 ml-6`}
        onClick={() => {
          setOpen(true);
        }}
      >
        <Plus aria-hidden="true" className="h-3.5 w-3.5" />
        Add {what}
      </button>
    );
  }
  return (
    <div className="ml-6 mt-1">
      <RunEditor
        label={`new ${what}`}
        runs={[]}
        placeholder={kind === "bullet" ? "Describe an accomplishment" : "Add a line"}
        onDone={(runs) => {
          setOpen(false);
          if (runs !== null && runs.some((r) => r.text.trim() !== "")) {
            send([
              {
                op: "insert",
                parent_id: parent.id,
                after_id: after,
                node: { kind, runs },
              },
            ]);
          }
        }}
      />
    </div>
  );
}

function SkillsRow({ node, selected, select, send }: { node: Node } & Ctx) {
  return (
    <div
      className={`mb-1 flex items-start gap-2 rounded-lg p-0.5 ${selected === node.id ? "bg-sea-soft" : ""}`}
      onClick={() => {
        select(node.id);
      }}
    >
      {node.fields?.label !== undefined && (
        <div className="shrink-0 pt-0.5 font-medium">
          <FieldEditor
            label="skills label"
            value={node.fields.label}
            onSave={(label) => {
              send([{ op: "edit_fields", node_id: node.id, fields: { label } }]);
            }}
            {...styleOf(node, "label", send)}
          />
        </div>
      )}
      <div className="min-w-0 flex-1">
        <FieldEditor
          label="skills"
          value={(node.items ?? []).join(", ")}
          onSave={(text) => {
            const items = text
              .split(",")
              .map((s) => s.trim())
              .filter((s) => s !== "");
            send([{ op: "edit_fields", node_id: node.id, items }]);
          }}
        />
      </div>
      <Eye node={node} send={send} />
    </div>
  );
}

function HeaderBlock({ node, ...ctx }: { node: Node } & Ctx) {
  return (
    <div className="mb-3 rounded-lg border-2 border-ink bg-paper p-2">
      <FieldEditor
        label="name"
        value={node.fields?.name ?? ""}
        strong
        onSave={(name) => {
          ctx.send([{ op: "edit_fields", node_id: node.id, fields: { name } }]);
        }}
        {...styleOf(node, "name", ctx.send)}
      />
      {(node.children ?? []).map((c) => {
        const auto = autoTarget(c.fields?.type, c.fields?.text ?? "");
        return (
          <div key={c.id} className="mt-1">
            <FieldEditor
              label={c.fields?.type ?? "contact"}
              value={c.fields?.text ?? ""}
              onSave={(text) => {
                ctx.send([{ op: "edit_fields", node_id: c.id, fields: { text } }]);
              }}
              {...styleOf(c, "text", ctx.send)}
            />
            <div className="pl-3">
              <FieldEditor
                label={`${c.fields?.type ?? "contact"} link`}
                value={c.fields?.url ?? ""}
                small
                allowEmpty
                icon={<Link2 aria-hidden="true" className="h-3 w-3 shrink-0" />}
                empty={auto === null ? "Add a link" : `Opens ${auto} (automatic)`}
                check={linkProblem}
                onSave={(url) => {
                  ctx.send([{ op: "edit_fields", node_id: c.id, fields: { url } }]);
                }}
              />
            </div>
          </div>
        );
      })}
    </div>
  );
}

/** Click to edit; Enter or leaving the box saves, Escape cancels. A value `check` refuses stays
 * open with its reason; `allowEmpty` lets "" through (clearing a field such as a link). With
 * `onStyle`, the box shows a style bar (bold, italic, underline, Subtitle, colour) for the whole
 * field, and read mode shows the field in its style. */
function FieldEditor({
  label,
  value,
  onSave,
  strong = false,
  muted = false,
  small = false,
  allowEmpty = false,
  empty,
  icon,
  check,
  fieldStyle,
  onStyle,
  open = false,
  onClose,
}: {
  label: string;
  value: string;
  onSave: (value: string) => void;
  strong?: boolean;
  muted?: boolean;
  small?: boolean;
  allowEmpty?: boolean;
  empty?: string;
  icon?: ReactNode;
  check?: (value: string) => string | null;
  fieldStyle?: FieldStyle | undefined;
  onStyle?: (style: FieldStyle) => void;
  open?: boolean;
  onClose?: () => void;
}) {
  const [draft, setDraft] = useState<string | null>(open ? value : null);
  if (draft === null) {
    return (
      <button
        className={`w-full rounded-md text-left hover:bg-sun-soft ${icon === undefined ? "block" : "flex items-center gap-1"} ${strong ? "font-semibold" : ""} ${muted ? "text-muted line-through" : ""} ${small ? "text-xs text-muted" : ""}`}
        aria-label={`Edit ${label}`}
        style={fieldCss(fieldStyle)}
        onClick={() => {
          setDraft(value);
        }}
      >
        {icon}
        {value === "" ? <span className="text-muted">{empty ?? `(${label})`}</span> : value}
      </button>
    );
  }
  const trimmed = draft.trim();
  const problem = trimmed === "" || check === undefined ? null : check(trimmed);
  const finish = (save: boolean) => {
    if (save && problem !== null) return; // keep the box open with its reason
    if (save && trimmed !== value.trim() && (trimmed !== "" || allowEmpty)) {
      onSave(allowEmpty ? trimmed : draft);
    }
    setDraft(null);
    onClose?.();
  };
  return (
    <div>
      {onStyle !== undefined && <FieldStyleBar style={fieldStyle} onStyle={onStyle} />}
      <input
        autoFocus
        aria-label={label}
        aria-invalid={problem !== null}
        className="field w-full !p-1 text-sm tracking-normal normal-case"
        style={fieldCss(fieldStyle)}
        value={draft}
        onBlur={() => {
          finish(problem === null);
        }}
        onChange={(e) => {
          setDraft(e.target.value);
        }}
        onKeyDown={(e) => {
          if (e.key === "Escape") finish(false);
          if (e.key === "Enter") finish(true);
        }}
      />
      {problem !== null && <p className="text-xs font-semibold text-danger">{problem}</p>}
    </div>
  );
}
