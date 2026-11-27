"""Apply edit ops (tailoring) and studio ops (user) to a version, producing the next version.

Versions are immutable: both functions return a new `DocumentVersion` (version + 1) and never
change their input. Each op is checked by `validate.py` against the tree as it stands, and every
intermediate tree is re-validated, so an invalid op raises `InvalidOp` (with its index) and
nothing is applied. Change records follow DOCUMENT_MODEL.md → Change tracking and D-49.
"""

import re
from collections.abc import Callable, Mapping, Sequence
from typing import cast
from uuid import UUID

from pydantic import JsonValue, ValidationError

from shortlist.docmodel.ids import new_node_id
from shortlist.docmodel.models import (
    Change,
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
from shortlist.docmodel.tree import index, insert, remove, replace, subtree_ids
from shortlist.docmodel.validate import InvalidOp, Rule, check_edit_op, check_studio_op

IdFactory = Callable[[], str]
# The code pane's parser lives in the adapter (adapters/ imports docmodel, not the reverse).
TexParser = Callable[[str, DocumentVersion], tuple[ContentTree, StyleSpec]]

_BOLD = re.compile(r"\*\*(.+?)\*\*")


def text_to_runs(text: str, *, bold_keywords: bool) -> list[Run]:
    """Writers return plain text. `**term**` becomes a bold run only if the document bolds terms."""
    text = text.strip()
    if not bold_keywords:
        return [Run(text=_BOLD.sub(r"\1", text))]
    runs: list[Run] = []
    pos = 0
    for m in _BOLD.finditer(text):
        if m.start() > pos:
            runs.append(Run(text=text[pos : m.start()]))
        runs.append(Run(text=m.group(1), bold=True))
        pos = m.end()
    if pos < len(text):
        runs.append(Run(text=text[pos:]))
    return runs


def _dump_runs(node: Node) -> JsonValue:
    return [r.model_dump(mode="json") for r in node.runs]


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
    change = {
        "op_id": op.op_id,
        "op": op.op,
        "node_id": op.node_id,
        "cites": op.cites,
        "reason": op.reason,
    }
    bold = style.bullets.bold_keywords

    if op.op in ("rewrite_bullet", "rewrite_summary"):
        assert op.node_id is not None
        assert op.text is not None
        node = ix.nodes[op.node_id]
        runs = text_to_runs(op.text, bold_keywords=bold)
        before: JsonValue = {
            "runs": _dump_runs(node),
            "origin": node.origin,
            "evidence": list(node.evidence),
        }
        evidence = sorted(set(op.cites["text"]))
        tree = replace(
            tree,
            node.id,
            lambda n: n.model_copy(update={"runs": runs, "origin": "tailor", "evidence": evidence}),
        )
        after: JsonValue = {
            "runs": [r.model_dump(mode="json") for r in runs],
            "origin": "tailor",
            "evidence": cast(JsonValue, evidence),
        }
    elif op.op == "add_bullet":
        assert op.parent_id is not None
        assert op.text is not None
        new = Node(id=new_id(), kind="bullet", runs=text_to_runs(op.text, bold_keywords=bold),
                   origin="tailor", evidence=sorted(set(op.cites["text"])))  # fmt: skip
        tree = insert(tree, op.parent_id, op.after_id, new)
        before, after = None, {"node": new.model_dump(mode="json")}
        change["node_id"] = new.id
    elif op.op == "move":
        assert op.node_id is not None
        assert op.parent_id is not None
        node = ix.nodes[op.node_id]
        before = {"parent_id": ix.parent[node.id], "after_id": ix.preceding_sibling(node.id)}
        tree = insert(remove(tree, node.id), op.parent_id, op.after_id, node)
        after = {"parent_id": op.parent_id, "after_id": op.after_id}
    elif op.op == "hide":
        assert op.node_id is not None
        node = ix.nodes[op.node_id]
        before, after = {"hidden": node.hidden}, {"hidden": True}
        tree = replace(tree, node.id, lambda n: n.model_copy(update={"hidden": True}))
    elif op.op in ("rewrite_skills_row", "rewrite_tech"):
        assert op.node_id is not None
        assert op.items is not None
        node = ix.nodes[op.node_id]
        items = [i.strip() for i in op.items if i.strip()]
        before = cast(
            JsonValue,
            {"items": list(node.items), "origin": node.origin, "evidence": list(node.evidence)},
        )
        evidence = sorted(set(node.evidence) | set(cited))
        origin = (
            "tailor" if node.kind == "skills_row" else node.origin
        )  # entry fields stay the user's
        tree = replace(
            tree,
            node.id,
            lambda n: n.model_copy(update={"items": items, "origin": origin, "evidence": evidence}),
        )
        after = cast(JsonValue, {"items": items, "origin": origin, "evidence": evidence})
    else:  # suggest: recorded, never applied
        before, after = None, op.suggestion
    return tree, Change.model_validate({**change, "before": before, "after": after})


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
    for i, op in enumerate(ops):
        try:
            if op.op_id in seen:
                raise InvalidOp(Rule.DUPLICATE_OP_ID, f"op_id {op.op_id!r} is used twice")
            seen.add(op.op_id)
            check_edit_op(tree, op, facts)
            tree, change = _apply_edit(tree, op, version.style, new_id)
            tree = _validated(tree)
        except InvalidOp as exc:
            exc.index = i
            raise
        changes.append(change)
    return _next_version(version, tree, version.style, changes, created_by="tailor", run_id=run_id)


# --------------------------------------------------------------------------- studio ops


def _build(node: NewNode, new_id: IdFactory) -> Node:
    return Node(id=new_id(), kind=node.kind, fields=dict(node.fields), runs=list(node.runs),
                items=list(node.items), latex=node.latex, origin="user",
                children=[_build(c, new_id) for c in node.children])  # fmt: skip


def _merge(base: JsonValue, patch: JsonValue) -> JsonValue:
    if isinstance(base, dict) and isinstance(patch, dict):
        out = dict(base)
        for key, value in patch.items():
            out[key] = _merge(base.get(key), value) if key in base else value
        return out
    return patch


def _accept_for(changes: list[Change], node_ids: set[str]) -> list[Change]:
    """A studio edit to a changed node accepts its pending changes, with the edit on top."""
    return [
        c.model_copy(update={"status": "accepted"})
        if c.status == "pending" and c.node_id in node_ids
        else c
        for c in changes
    ]


def _reject(tree: ContentTree, change: Change) -> ContentTree:
    """Restore a change's `before` (D-49)."""
    before = change.before
    node_id = change.node_id
    if change.op == "suggest" or node_id is None:
        return tree
    if change.op == "add_bullet":
        return remove(tree, node_id)
    assert isinstance(before, dict)
    if change.op == "move":
        parent, after = before["parent_id"], before["after_id"]
        assert isinstance(parent, str)
        assert after is None or isinstance(after, str)
        ix = index(remove(tree, node_id))
        target = ix.get(parent)
        if after is not None and (target is None or after not in {c.id for c in target.children}):
            after = None
        node = index(tree).nodes[node_id]
        return insert(remove(tree, node_id), parent, after, node)
    update: dict[str, object] = {}
    if change.op == "hide":
        update["hidden"] = before["hidden"]
    elif change.op in ("rewrite_bullet", "rewrite_summary"):
        update["runs"] = [Run.model_validate(r) for r in before["runs"]]  # type: ignore[union-attr]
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
        except InvalidOp as exc:
            exc.index = i
            raise
    return _next_version(version, current.tree, current.style, list(current.changes),
                         created_by="studio", run_id=None)  # fmt: skip


def _apply_studio(
    version: DocumentVersion, op: StudioOp, new_id: IdFactory, parse_tex: TexParser | None
) -> DocumentVersion:
    tree, style, changes = version.tree, version.style, list(version.changes)
    if isinstance(op, MoveOp):
        node = index(tree).nodes[op.node_id]
        tree = insert(remove(tree, node.id), op.parent_id, op.after_id, node)
        changes = _accept_for(changes, {node.id})
    elif isinstance(op, EditFieldsOp):

        def edit(n: Node) -> Node:
            fields = {**n.fields, **op.fields}
            fields = {k: v for k, v in fields.items() if v != ""}  # "" clears an optional field
            items = list(op.items) if op.items is not None else n.items
            return n.model_copy(update={"fields": fields, "items": items, "origin": "user"})

        tree = replace(tree, op.node_id, edit)
        changes = _accept_for(changes, {op.node_id})
    elif isinstance(op, EditRunsOp):
        tree = replace(
            tree,
            op.node_id,
            lambda n: n.model_copy(update={"runs": list(op.runs), "origin": "user"}),
        )
        changes = _accept_for(changes, {op.node_id})
    elif isinstance(op, InsertOp):
        tree = insert(tree, op.parent_id, op.after_id, _build(op.node, new_id))
    elif isinstance(op, DeleteOp):
        gone = subtree_ids(index(tree).nodes[op.node_id])
        tree = remove(tree, op.node_id)
        changes = _accept_for(changes, gone)
    elif isinstance(op, FlagOp):
        flag = "hidden" if op.op in ("hide", "unhide") else "pinned"
        value = op.op in ("hide", "pin")
        tree = replace(tree, op.node_id, lambda n: n.model_copy(update={flag: value}))
        if flag == "hidden":
            changes = _accept_for(changes, {op.node_id})
    elif isinstance(op, SetStyleOp):
        try:
            style = StyleSpec.model_validate(_merge(style.model_dump(mode="json"), op.style))
        except ValidationError as exc:
            raise InvalidOp(Rule.INVALID_RESULT, exc.errors()[0]["msg"]) from exc
    elif isinstance(op, SetAdapterOp):
        style = style.model_copy(update={"adapter": op.adapter, "adapter_params": {}})
    elif isinstance(op, ReplaceTexOp):
        assert parse_tex is not None
        tree, style = parse_tex(op.tex, version)
        changes = [
            c.model_copy(update={"status": "accepted"}) if c.status == "pending" else c
            for c in changes
        ]
    else:  # ChangeDecisionOp
        decided = next(c for c in changes if c.op_id == op.op_id)
        if op.op == "reject_change":
            tree = _reject(tree, decided)
        status = "accepted" if op.op == "accept_change" else "rejected"
        changes = [
            c.model_copy(update={"status": status}) if c.op_id == op.op_id else c for c in changes
        ]
    tree = _validated(tree)
    return version.model_copy(update={"tree": tree, "style": style, "changes": changes})
