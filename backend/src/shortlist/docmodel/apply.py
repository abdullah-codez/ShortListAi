"""Apply edit ops (tailoring) and studio ops (user) to a version, producing the next version.

Versions are immutable: both functions return a new `DocumentVersion` (version + 1) and never
change their input. Each op is checked by `validate.py` against the tree as it stands, and every
intermediate tree is re-validated, so an invalid op raises `InvalidOp` (with its index) and
nothing is applied. Change records follow DOCUMENT_MODEL.md → Change tracking, D-49 and D-50.
"""

import difflib
from collections.abc import Callable, Mapping, Sequence
from typing import Any, cast
from uuid import UUID

from pydantic import JsonValue, ValidationError

from shortlist.docmodel.ids import new_node_id
from shortlist.docmodel.models import (
    Change,
    ChangeDecisionOp,
    ContentTree,
    DeleteOp,
    DocumentVersion,
    EditFieldsOp,
    EditOp,
    EditRunsOp,
    FlagOp,
    InsertOp,
    MoveOp,
    NewNode,
    Node,
    ReplaceTexOp,
    Run,
    SetAdapterOp,
    SetStyleOp,
    StudioOp,
    StyleSpec,
)
from shortlist.docmodel.tree import MissingNode, index, insert, remove, replace, subtree_ids
from shortlist.docmodel.validate import (
    BOLD_MARK,
    OP_ASPECT,
    InvalidOp,
    Rule,
    check_edit_op,
    check_studio_op,
    plain_text,
)

IdFactory = Callable[[], str]
# The code pane's parser lives in the adapter (adapters/ imports docmodel, not the reverse).
TexParser = Callable[[str, DocumentVersion], tuple[ContentTree, StyleSpec]]


def _arg[T](value: T | None, name: str) -> T:
    if value is None:  # validate.py already guarantees this; never rely on `assert`
        raise InvalidOp(Rule.WRONG_ARGS, f"missing {name}")
    return value


def text_to_runs(text: str, *, bold_keywords: bool) -> list[Run]:
    """Writers return plain text. `**term**` becomes a bold run only if the document bolds terms."""
    if not bold_keywords:
        return [Run(text=plain_text(text))]
    text = text.strip()
    runs: list[Run] = []
    pos = 0
    for m in BOLD_MARK.finditer(text):
        if m.start() > pos:
            runs.append(Run(text=text[pos : m.start()].replace("**", "")))
        runs.append(Run(text=m.group(1), bold=True))
        pos = m.end()
    if pos < len(text):
        runs.append(Run(text=text[pos:].replace("**", "")))
    return [r for r in runs if r.text]


def _validated(tree: ContentTree) -> ContentTree:
    try:
        return ContentTree.model_validate(tree.model_dump(mode="json"))
    except ValidationError as exc:
        first = exc.errors()[0]["msg"] if exc.errors() else str(exc)
        raise InvalidOp(Rule.INVALID_RESULT, first) from exc


def _next_version(
    version: DocumentVersion,
    tree: ContentTree,
    style: StyleSpec,
    changes: list[Change],
    *,
    created_by: str,
    run_id: UUID | None,
) -> DocumentVersion:
    return DocumentVersion.model_validate(
        {
            **version.model_dump(mode="json"),
            "version": version.version + 1,
            "parent_version": version.version,
            "tree": tree.model_dump(mode="json"),
            "style": style.model_dump(mode="json"),
            "created_by": created_by,
            "run_id": str(run_id) if run_id else None,
            "changes": [c.model_dump(mode="json") for c in changes],
        }
    )


# --------------------------------------------------------------------------- edit ops


def _apply_edit(
    tree: ContentTree, op: EditOp, style: StyleSpec, new_id: IdFactory
) -> tuple[ContentTree, Change]:
    ix = index(tree)
    cited = sorted({f for ids in op.cites.values() for f in ids})
    change: dict[str, JsonValue] = {
        "op_id": op.op_id,
        "op": op.op,
        "node_id": op.node_id,
        "cites": cast(JsonValue, op.cites),
        "reason": op.reason,
    }
    bold = style.bullets.bold_keywords
    before: JsonValue
    after: JsonValue

    if op.op in ("rewrite_bullet", "rewrite_summary"):
        node = ix.nodes[_arg(op.node_id, "node_id")]
        runs = text_to_runs(_arg(op.text, "text"), bold_keywords=bold)
        evidence = sorted(set(op.cites["text"]))
        before = cast(
            JsonValue,
            {
                "runs": [r.model_dump(mode="json") for r in node.runs],
                "origin": node.origin,
                "evidence": list(node.evidence),
            },
        )
        upd: dict[str, object] = {"runs": runs, "origin": "tailor", "evidence": evidence}
        tree = replace(tree, node.id, lambda n: n.model_copy(update=upd))
        after = cast(
            JsonValue,
            {
                "runs": [r.model_dump(mode="json") for r in runs],
                "origin": "tailor",
                "evidence": evidence,
            },
        )
    elif op.op == "add_bullet":
        new = Node(
            id=new_id(),
            kind="bullet",
            runs=text_to_runs(_arg(op.text, "text"), bold_keywords=bold),
            origin="tailor",
            evidence=sorted(set(op.cites["text"])),
        )
        tree = insert(tree, _arg(op.parent_id, "parent_id"), op.after_id, new)
        before, after = None, {"node": new.model_dump(mode="json")}
        change["node_id"] = new.id
    elif op.op == "move":
        node = ix.nodes[_arg(op.node_id, "node_id")]
        before = {"parent_id": ix.parent[node.id], "after_id": ix.preceding_sibling(node.id)}
        parent_id = _arg(op.parent_id, "parent_id")
        tree = insert(remove(tree, node.id), parent_id, op.after_id, node)
        after = {"parent_id": parent_id, "after_id": op.after_id}
    elif op.op == "hide":
        node = ix.nodes[_arg(op.node_id, "node_id")]
        before, after = {"hidden": node.hidden}, {"hidden": True}
        tree = replace(tree, node.id, lambda n: n.model_copy(update={"hidden": True}))
    elif op.op in ("rewrite_skills_row", "rewrite_tech"):
        node = ix.nodes[_arg(op.node_id, "node_id")]
        items = [i.strip() for i in _arg(op.items, "items")]
        before = cast(
            JsonValue,
            {"items": list(node.items), "origin": node.origin, "evidence": list(node.evidence)},
        )
        evidence = sorted(set(node.evidence) | set(cited))
        # Entry fields stay the user's; only a skills row becomes tailor-written.
        origin = "tailor" if node.kind == "skills_row" else node.origin
        upd = {"items": items, "origin": origin, "evidence": evidence}
        tree = replace(tree, node.id, lambda n: n.model_copy(update=upd))
        after = cast(JsonValue, {"items": items, "origin": origin, "evidence": evidence})
    elif op.op == "rewrite_headline":  # D-87: the header's text line, nothing else
        node = ix.nodes[_arg(op.node_id, "node_id")]
        text = " ".join(_arg(op.text, "text").split())
        before, after = {"text": node.fields.get("text", "")}, {"text": text}
        fields = {**node.fields, "text": text}
        tree = replace(tree, node.id, lambda n: n.model_copy(update={"fields": fields}))
    else:  # suggest: recorded, never applied
        before, after = None, op.suggestion
    return tree, Change.model_validate({**change, "before": before, "after": after})


def _pending_aspects(changes: Sequence[Change]) -> set[tuple[str, str]]:
    # An added bullet's text counts as changed: a later rewrite can't swap in new facts (D-50).
    aspect = {**OP_ASPECT, "add_bullet": "text"}
    return {
        (c.node_id, aspect[c.op])
        for c in changes
        if c.status == "pending" and c.node_id is not None and c.op in aspect
    }


def apply_edit_ops(
    version: DocumentVersion,
    ops: Sequence[EditOp],
    *,
    facts: Mapping[str, str | None],
    run_id: UUID | None,
    new_id: IdFactory = new_node_id,
) -> DocumentVersion:
    """Apply a tailoring batch. `facts` maps every known fact id to its node id (or None)."""
    tree = version.tree
    changes = list(version.changes)
    seen = {c.op_id for c in changes}
    taken = _pending_aspects(changes)
    for i, op in enumerate(ops):
        try:
            if op.op_id in seen:
                raise InvalidOp(Rule.DUPLICATE_OP_ID, f"op_id {op.op_id!r} is used twice")
            seen.add(op.op_id)
            check_edit_op(tree, op, facts, taken=taken)
            tree, change = _apply_edit(tree, op, version.style, new_id)
            tree = _validated(tree)
        except MissingNode as exc:
            raise InvalidOp(Rule.UNKNOWN_NODE, str(exc), index=i) from exc
        except InvalidOp as exc:
            exc.index = i
            raise
        taken |= _pending_aspects([change])
        changes.append(change)
    return _next_version(version, tree, version.style, changes, created_by="tailor", run_id=run_id)


# --------------------------------------------------------------------------- studio ops


_SLOT_LOOK = ("bold", "italic", "smallcaps", "size_pt")


def _row_layout(params: Mapping[str, Any]) -> dict[str, Any]:
    """`adapter_params` reduced to the per-section entry rows, without their styling: the part
    every adapter reads the same way."""
    rows = params.get("entry_rows")
    if not isinstance(rows, dict) or not rows:
        return {}
    plain: dict[str, Any] = {}
    for kind, kept in rows.items():
        if not isinstance(kept, list):
            return {}
        plain[kind] = [
            {
                side: {k: v for k, v in slot.items() if k not in _SLOT_LOOK}
                for side, slot in row.items()
                if isinstance(slot, dict)
            }
            for row in kept
            if isinstance(row, dict)
        ]
    return {"entry_rows": plain}


def _build(node: NewNode, new_id: IdFactory) -> Node:
    try:
        return Node(
            id=new_id(),
            kind=node.kind,
            fields=dict(node.fields),
            runs=list(node.runs),
            items=list(node.items),
            latex=node.latex,
            origin="user",
            children=[_build(c, new_id) for c in node.children],
        )
    except ValidationError as exc:
        raise InvalidOp(Rule.INVALID_RESULT, exc.errors()[0]["msg"]) from exc


def _merge(base: JsonValue, patch: JsonValue) -> JsonValue:
    if isinstance(base, dict) and isinstance(patch, dict):
        out = dict(base)
        for key, value in patch.items():
            out[key] = _merge(base.get(key), value) if key in base else value
        return out
    return patch


def _decide_for(changes: list[Change], node_ids: set[str], status: str) -> list[Change]:
    return [
        c.model_copy(update={"status": status})
        if c.status == "pending" and c.node_id in node_ids
        else c
        for c in changes
    ]


def _moved(old: list[str], new: list[str]) -> set[str]:
    """Children whose order changed: the survivors outside the longest common subsequence of the
    two orders. Inserting or deleting a sibling moves nobody."""
    kept = set(new)
    survivors = [c for c in old if c in kept]
    order = [c for c in new if c in set(survivors)]
    matcher = difflib.SequenceMatcher(a=survivors, b=order, autojunk=False)
    stayed = {survivors[b.a + k] for b in matcher.get_matching_blocks() for k in range(b.size)}
    return set(survivors) - stayed


def _edited_nodes(old: ContentTree, new: ContentTree) -> set[str]:
    """Ids of `old`'s nodes that `new` drops, edits (own fields, not provenance), re-parents or
    moves among their siblings."""
    before, after = index(old), index(new)
    edited: set[str] = set()
    own = {"children", "origin"}
    for node_id, node in before.nodes.items():
        other = after.nodes.get(node_id)
        if (
            other is None
            or before.parent[node_id] != after.parent.get(node_id)
            or node.model_dump(exclude=own) != other.model_dump(exclude=own)
        ):
            edited.add(node_id)
        elif (old_ids := [c.id for c in node.children]) != (
            new_ids := [c.id for c in other.children]
        ):
            edited |= _moved(old_ids, new_ids)
    return edited


def _stale_moves(changes: list[Change], new: ContentTree) -> set[str]:
    """Nodes of pending moves whose `before` sibling is gone or now lives under another parent:
    a reject could no longer restore their place, so the user's edit settles them."""
    tree = index(new)
    out: set[str] = set()
    for c in changes:
        if c.status == "pending" and c.op == "move" and c.node_id and isinstance(c.before, dict):
            after_id = c.before.get("after_id")
            if isinstance(after_id, str) and (
                after_id not in tree.nodes or tree.parent.get(after_id) != c.before.get("parent_id")
            ):
                out.add(c.node_id)
    return out


def _reject(tree: ContentTree, change: Change) -> ContentTree:
    """Restore a change's `before` (D-49). validate.py has checked the target still exists."""
    before = change.before
    node_id = change.node_id
    if change.op == "suggest" or node_id is None:
        return tree
    if change.op == "add_bullet":
        return remove(tree, node_id)
    if not isinstance(before, dict):
        raise InvalidOp(Rule.CHANGE_STALE, f"change {change.op_id} has no `before` to restore")
    if change.op == "move":
        parent, after = before.get("parent_id"), before.get("after_id")
        if not isinstance(parent, str) or not (after is None or isinstance(after, str)):
            raise InvalidOp(Rule.CHANGE_STALE, f"change {change.op_id} has a malformed `before`")
        node = index(tree).nodes[node_id]
        without = remove(tree, node_id)
        siblings = {c.id for c in index(without).nodes[parent].children}
        return insert(without, parent, after if after in siblings else None, node)
    update: dict[str, object] = {}
    if change.op == "hide":
        update["hidden"] = before["hidden"]
    elif change.op == "rewrite_headline":
        node = index(tree).nodes[node_id]
        update["fields"] = {**node.fields, "text": str(before.get("text", ""))}
    elif change.op in ("rewrite_bullet", "rewrite_summary"):
        runs = before["runs"]
        update["runs"] = [Run.model_validate(r) for r in runs] if isinstance(runs, list) else []
    else:
        update["items"] = before["items"]
    if "origin" in before:
        update["origin"] = before["origin"]
        update["evidence"] = before["evidence"]
    return replace(tree, node_id, lambda n: n.model_copy(update=update))


def apply_studio_ops(
    version: DocumentVersion,
    ops: Sequence[StudioOp],
    *,
    new_id: IdFactory = new_node_id,
    parse_tex: TexParser | None = None,
) -> DocumentVersion:
    """Apply the user's studio batch as one new version."""
    current = version
    for i, op in enumerate(ops):
        try:
            check_studio_op(current, op, has_tex_parser=parse_tex is not None)
            current = _apply_studio(current, op, new_id, parse_tex)
        except MissingNode as exc:
            raise InvalidOp(Rule.UNKNOWN_NODE, str(exc), index=i) from exc
        except InvalidOp as exc:
            exc.index = i
            raise
    return _next_version(
        version,
        current.tree,
        current.style,
        list(current.changes),
        created_by="studio",
        run_id=None,
    )


def _apply_studio(
    version: DocumentVersion, op: StudioOp, new_id: IdFactory, parse_tex: TexParser | None
) -> DocumentVersion:
    tree, style, changes = version.tree, version.style, list(version.changes)
    if isinstance(op, MoveOp):
        node = index(tree).nodes[op.node_id]
        tree = insert(remove(tree, node.id), op.parent_id, op.after_id, node)
        changes = _decide_for(changes, {node.id}, "accepted")
    elif isinstance(op, EditFieldsOp):

        def edit(n: Node) -> Node:
            fields = {**n.fields, **op.fields}
            fields = {k: v for k, v in fields.items() if v != ""}  # "" clears an optional field
            items = list(op.items) if op.items is not None else n.items
            styles = {**n.field_styles, **op.styles}
            cleared = {
                k for k, v in op.fields.items() if v == ""
            }  # a cleared field loses its style
            styles = {k: v for k, v in styles.items() if not v.is_default() and k not in cleared}
            update = {"fields": fields, "items": items, "field_styles": styles, "origin": "user"}
            return n.model_copy(update=update)  # the whole tree is validated afterwards

        tree = replace(tree, op.node_id, edit)
        changes = _decide_for(changes, {op.node_id}, "accepted")
    elif isinstance(op, EditRunsOp):
        runs_update: dict[str, object] = {"runs": list(op.runs), "origin": "user"}
        tree = replace(tree, op.node_id, lambda n: n.model_copy(update=runs_update))
        changes = _decide_for(changes, {op.node_id}, "accepted")
    elif isinstance(op, InsertOp):
        tree = insert(tree, op.parent_id, op.after_id, _build(op.node, new_id))
    elif isinstance(op, DeleteOp):
        gone = subtree_ids(index(tree).nodes[op.node_id])
        tree = remove(tree, op.node_id)
        changes = _decide_for(changes, gone, "accepted")
    elif isinstance(op, FlagOp):
        flag = "hidden" if op.op in ("hide", "unhide") else "pinned"
        value = op.op in ("hide", "pin")
        tree = replace(tree, op.node_id, lambda n: n.model_copy(update={flag: value}))
        if op.op == "unhide":  # undoing a tailoring hide rejects it
            hides = {c.op_id for c in changes if c.op == "hide" and c.node_id == op.node_id}
            changes = [
                c.model_copy(update={"status": "rejected"})
                if c.op_id in hides and c.status == "pending"
                else c
                for c in changes
            ]
            changes = _decide_for(changes, {op.node_id}, "accepted")
        elif op.op == "hide":
            changes = _decide_for(changes, {op.node_id}, "accepted")
    elif isinstance(op, SetStyleOp):
        try:
            style = StyleSpec.model_validate(_merge(style.model_dump(mode="json"), op.style))
        except ValidationError as exc:
            raise InvalidOp(Rule.INVALID_RESULT, exc.errors()[0]["msg"]) from exc
    elif isinstance(op, SetAdapterOp):
        # the generic adapter keeps which fields each section's rows show, not how they look;
        # Jake's has its own fixed layouts (D-83)
        kept = _row_layout(style.adapter_params) if op.adapter == "generic" else {}
        style = style.model_copy(update={"adapter": op.adapter, "adapter_params": kept})
    elif isinstance(op, ReplaceTexOp):
        if parse_tex is None:
            raise InvalidOp(Rule.NO_TEX_PARSER, "replace_tex needs the adapter's parser")
        new_tree, style = parse_tex(op.tex, version)
        # DOCUMENT_MODEL.md → Change tracking: only a change whose node the user edited is
        # accepted; re-saving the code unchanged leaves every change pending.
        edited = _edited_nodes(tree, new_tree) | _stale_moves(changes, new_tree)
        changes = _decide_for(changes, edited, "accepted")
        tree = new_tree
    elif isinstance(op, ChangeDecisionOp):
        decided = next(c for c in changes if c.op_id == op.op_id)
        if op.op == "reject_change":
            tree = _reject(tree, decided)
        status = "accepted" if op.op == "accept_change" else "rejected"
        changes = [
            c.model_copy(update={"status": status}) if c.op_id == op.op_id else c for c in changes
        ]
    tree = _validated(tree)
    return version.model_copy(update={"tree": tree, "style": style, "changes": changes})
