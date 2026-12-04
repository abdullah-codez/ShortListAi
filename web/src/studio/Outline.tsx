import { DndContext, closestCenter, type DragEndEvent } from "@dnd-kit/core";
import { SortableContext, useSortable, verticalListSortingStrategy } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { useState, type ReactNode } from "react";
import type { StudioOp } from "../api/http";
import type { Node } from "../api/types.gen";
import { labelOf, moveTarget, runsText } from "./tree";

interface Ctx {
  selected: string | null;
  select: (id: string) => void;
  send: (ops: StudioOp[]) => void;
}

/** The document as an outline: drag to reorder, click text to edit, eye to hide or show. */
export function Outline({ root, ...ctx }: { root: Node } & Ctx) {
  return (
    <div className="text-sm">
      {root.children?.map((top) =>
        top.kind === "header" ? <HeaderBlock key={top.id} node={top} {...ctx} /> : null,
      )}
      <Sortable
        parent={root}
        nodes={(root.children ?? []).filter((n) => n.kind === "section")}
        send={ctx.send}
      >
        {(node) => <Section node={node} {...ctx} />}
      </Sortable>
    </div>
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
        className="cursor-grab select-none px-1 text-slate-400"
        {...attributes}
        {...listeners}
      >
        ⋮⋮
      </button>
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  );
}

function Eye({ node, send }: { node: Node; send: (ops: StudioOp[]) => void }) {
  const hidden = node.hidden === true;
  return (
    <button
      aria-label={hidden ? "Show" : "Hide"}
      title={hidden ? "Show on the page" : "Hide from the page"}
      className="px-1 text-slate-500"
      onClick={() => {
        send([{ op: hidden ? "unhide" : "hide", node_id: node.id }]);
      }}
    >
      {hidden ? "◌" : "●"}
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
  return (
    <section
      className={`mb-3 rounded-md border p-2 ${ctx.selected === node.id ? "border-indigo-500" : "border-slate-200"}`}
    >
      <div className="mb-1 flex items-center justify-between">
        <h3
          className={`font-semibold uppercase tracking-wide ${node.hidden === true ? "text-slate-400 line-through" : ""}`}
          onClick={() => {
            ctx.select(node.id);
          }}
        >
          {labelOf(node)}
        </h3>
        <Eye node={node} send={ctx.send} />
      </div>
      <Sortable parent={node} nodes={entries} send={ctx.send}>
        {(child) =>
          child.kind === "entry" ? (
            <Entry node={child} {...ctx} />
          ) : child.kind === "skills_row" ? (
            <SkillsRow node={child} {...ctx} />
          ) : (
            <TextLine node={child} {...ctx} />
          )
        }
      </Sortable>
    </section>
  );
}

function Entry({ node, ...ctx }: { node: Node } & Ctx) {
  const fields = node.fields ?? {};
  const bullets = (node.children ?? []).filter((c) => c.kind === "bullet");
  return (
    <div className={`mb-2 rounded p-1 ${ctx.selected === node.id ? "bg-indigo-50" : ""}`}>
      <div className="flex items-start justify-between gap-2">
        <div
          className="min-w-0 flex-1"
          onClick={() => {
            ctx.select(node.id);
          }}
        >
          {(["title", "org", "dates", "location"] as const).map((key) =>
            fields[key] === undefined ? null : (
              <FieldEditor
                key={key}
                label={key}
                value={fields[key]}
                onSave={(value) => {
                  ctx.send([{ op: "edit_fields", node_id: node.id, fields: { [key]: value } }]);
                }}
                strong={key === "title"}
              />
            ),
          )}
        </div>
        <Eye node={node} send={ctx.send} />
      </div>
      <Sortable parent={node} nodes={bullets} send={ctx.send}>
        {(b) => <TextLine node={b} {...ctx} />}
      </Sortable>
    </div>
  );
}

function TextLine({ node, selected, select, send }: { node: Node } & Ctx) {
  const hidden = node.hidden === true;
  return (
    <div
      className={`flex items-start gap-1 rounded p-0.5 ${selected === node.id ? "bg-indigo-50" : ""}`}
    >
      <span className="pt-1 text-slate-400">•</span>
      <div
        className="min-w-0 flex-1"
        onClick={() => {
          select(node.id);
        }}
      >
        <FieldEditor
          label="text"
          value={runsText(node)}
          multiline
          muted={hidden}
          onSave={(text) => {
            send([{ op: "edit_runs", node_id: node.id, runs: [{ text }] }]);
          }}
        />
      </div>
      <Eye node={node} send={send} />
    </div>
  );
}

function SkillsRow({ node, selected, select, send }: { node: Node } & Ctx) {
  return (
    <div
      className={`mb-1 flex items-start gap-2 rounded p-0.5 ${selected === node.id ? "bg-indigo-50" : ""}`}
      onClick={() => {
        select(node.id);
      }}
    >
      <span className="pt-1 font-medium">{node.fields?.label}</span>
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
    <div className="mb-3 rounded-md border border-slate-200 p-2">
      <FieldEditor
        label="name"
        value={node.fields?.name ?? ""}
        strong
        onSave={(name) => {
          ctx.send([{ op: "edit_fields", node_id: node.id, fields: { name } }]);
        }}
      />
      {(node.children ?? []).map((c) => (
        <FieldEditor
          key={c.id}
          label={c.fields?.type ?? "contact"}
          value={c.fields?.text ?? ""}
          onSave={(text) => {
            ctx.send([{ op: "edit_fields", node_id: c.id, fields: { text } }]);
          }}
        />
      ))}
    </div>
  );
}

/** Click to edit; Enter or leaving the box saves, Escape cancels. */
function FieldEditor({
  label,
  value,
  onSave,
  multiline = false,
  strong = false,
  muted = false,
}: {
  label: string;
  value: string;
  onSave: (value: string) => void;
  multiline?: boolean;
  strong?: boolean;
  muted?: boolean;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  if (draft === null) {
    return (
      <button
        className={`block w-full text-left ${strong ? "font-medium" : ""} ${muted ? "text-slate-400 line-through" : ""}`}
        aria-label={`Edit ${label}`}
        onClick={() => {
          setDraft(value);
        }}
      >
        {value === "" ? <span className="text-slate-400">({label})</span> : value}
      </button>
    );
  }
  const finish = (save: boolean) => {
    if (save && draft !== value && draft.trim() !== "") onSave(draft);
    setDraft(null);
  };
  const common = {
    autoFocus: true,
    "aria-label": label,
    className: "w-full rounded border border-indigo-400 p-1 text-sm",
    value: draft,
    onBlur: () => {
      finish(true);
    },
  };
  return multiline ? (
    <textarea
      {...common}
      rows={3}
      onChange={(e) => {
        setDraft(e.target.value);
      }}
      onKeyDown={(e) => {
        if (e.key === "Escape") finish(false);
        if (e.key === "Enter" && !e.shiftKey) {
          e.preventDefault();
          finish(true);
        }
      }}
    />
  ) : (
    <input
      {...common}
      onChange={(e) => {
        setDraft(e.target.value);
      }}
      onKeyDown={(e) => {
        if (e.key === "Escape") finish(false);
        if (e.key === "Enter") finish(true);
      }}
    />
  );
}
