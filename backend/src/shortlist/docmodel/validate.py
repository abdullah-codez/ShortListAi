"""Rules for edit ops (tailoring) and studio ops (user), docs/DOCUMENT_MODEL.md.

Each rule has a code. `check_edit_op` / `check_studio_op` raise `InvalidOp` for the first rule an
op breaks, against the tree as it stands before that op. `apply.py` calls them op by op, so a
batch is checked against its own earlier ops. The API maps `InvalidOp` to `400 invalid_op` with
the op index and reason.

There is deliberately no edit op that writes a locked field (invariant 2), and none that deletes
(invariant 4).
"""

from collections.abc import Mapping
from enum import StrEnum

from shortlist.docmodel.models import (
    CHILDREN_ALLOWED,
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
    SetAdapterOp,
    SetStyleOp,
    StudioOp,
)
from shortlist.docmodel.tree import TreeIndex, index, subtree_ids

BULLET_TEXT_MAX = 300  # DOCUMENT_MODEL.md: rewrite_bullet text is 1-300 chars
SUMMARY_TEXT_MAX = 600  # D-49
SUGGESTION_TYPES = frozenset({"section_order", "add_section", "other"})


class Rule(StrEnum):
    # Edit ops (tailoring)
    DUPLICATE_OP_ID = "duplicate_op_id"
    UNKNOWN_NODE = "unknown_node"
    WRONG_ARGS = "wrong_args"  # an op carries arguments its type doesn't take, or lacks one
    NO_REASON = "no_reason"
    PINNED = "pinned"  # tailoring never touches pinned nodes
    CITES_TEXT = "cites_text"  # text-writing ops cite at least one fact
    CITES_UNKNOWN = "cites_unknown"  # every cited id is a known fact
    TEXT_LENGTH = "text_length"
    REWRITE_TARGET = "rewrite_target"  # rewrite_bullet targets a bullet
    ADD_PARENT = "add_parent"  # add_bullet goes into an entry
    ADD_DUPLICATE_BASIS = "add_duplicate_basis"  # facts already behind a visible bullet there
    AFTER_NOT_SIBLING = "after_not_sibling"
    MOVE_TARGET = "move_target"  # tailoring moves bullets and entries only
    MOVE_SCOPE = "move_scope"  # bullets stay in their section; entries in their section
    HIDE_TARGET = "hide_target"  # bullets and entries only
    SKILLS_TARGET = "skills_target"
    TECH_TARGET = "tech_target"
    ITEMS_CITED = "items_cited"  # every added item cites a fact
    SUMMARY_TARGET = "summary_target"  # a paragraph in an existing summary section
    SUGGEST_SHAPE = "suggest_shape"
    # Studio ops (user)
    ROOT_FIXED = "root_fixed"
    HEADER_FIXED = "header_fixed"
    DROP_NOT_ALLOWED = "drop_not_allowed"  # STUDIO.md drop constraints
    MOVE_INTO_SELF = "move_into_self"
    RUNS_KIND = "runs_kind"
    ITEMS_KIND = "items_kind"
    INSERT_PARENT = "insert_parent"
    NO_TEX_PARSER = "no_tex_parser"
    CHANGE_NOT_PENDING = "change_not_pending"
    INVALID_RESULT = "invalid_result"  # the op would produce an invalid tree or style


class InvalidOp(ValueError):
    def __init__(self, rule: Rule, reason: str, *, index: int | None = None) -> None:
        super().__init__(f"{rule}: {reason}")
        self.rule = rule
        self.reason = reason
        self.index = index


def _require(condition: bool, rule: Rule, reason: str) -> None:
    if not condition:
        raise InvalidOp(rule, reason)


def _node(ix: TreeIndex, node_id: str | None, what: str = "node") -> Node:
    node = ix.get(node_id)
    if node is None:
        raise InvalidOp(Rule.UNKNOWN_NODE, f"{what} {node_id!r} doesn't exist")
    return node


def _after_ok(ix: TreeIndex, parent: Node, after_id: str | None, moving: str | None = None) -> None:
    if after_id is None:
        return
    siblings = {c.id for c in parent.children} - ({moving} if moving else set())
    _require(after_id in siblings, Rule.AFTER_NOT_SIBLING,
             f"{after_id!r} isn't a child of {parent.id!r}")  # fmt: skip


# --------------------------------------------------------------------------- edit ops

# Which EditOp arguments each op type takes (op_id, op, reason and cites are always allowed).
_EDIT_ARGS: dict[str, frozenset[str]] = {
    "rewrite_bullet": frozenset({"node_id", "text"}),
    "add_bullet": frozenset({"parent_id", "after_id", "text"}),
    "move": frozenset({"node_id", "parent_id", "after_id"}),
    "hide": frozenset({"node_id"}),
    "rewrite_skills_row": frozenset({"node_id", "items"}),
    "rewrite_tech": frozenset({"node_id", "items"}),
    "rewrite_summary": frozenset({"node_id", "text"}),
    "suggest": frozenset({"suggestion"}),
}
_EDIT_REQUIRED: dict[str, frozenset[str]] = {
    "rewrite_bullet": frozenset({"node_id", "text"}),
    "add_bullet": frozenset({"parent_id", "text"}),
    "move": frozenset({"node_id", "parent_id"}),
    "hide": frozenset({"node_id"}),
    "rewrite_skills_row": frozenset({"node_id", "items"}),
    "rewrite_tech": frozenset({"node_id", "items"}),
    "rewrite_summary": frozenset({"node_id", "text"}),
    "suggest": frozenset({"suggestion"}),
}
_OPTIONAL_ARGS = ("node_id", "parent_id", "after_id", "text", "items", "suggestion")


def _check_args(op: EditOp) -> None:
    given = {a for a in _OPTIONAL_ARGS if getattr(op, a) is not None}
    extra = given - _EDIT_ARGS[op.op]
    missing = _EDIT_REQUIRED[op.op] - given
    _require(not extra and not missing, Rule.WRONG_ARGS,
             f"{op.op} takes {sorted(_EDIT_ARGS[op.op])}; extra {sorted(extra)}, "
             f"missing {sorted(missing)}")  # fmt: skip
    if op.op == "suggest":
        _require(not op.cites, Rule.WRONG_ARGS, "suggest carries no cites")


def _check_cites_known(op: EditOp, facts: Mapping[str, str | None]) -> None:
    unknown = sorted({f for ids in op.cites.values() for f in ids} - set(facts))
    _require(not unknown, Rule.CITES_UNKNOWN, f"unknown fact ids {unknown}")


def _check_text(op: EditOp, limit: int) -> None:
    _require(bool(op.cites.get("text")), Rule.CITES_TEXT, f"{op.op} must cite facts for its text")
    text = (op.text or "").strip()
    _require(1 <= len(text) <= limit, Rule.TEXT_LENGTH, f"text must be 1-{limit} characters")


def _not_pinned(node: Node) -> None:
    _require(not node.pinned, Rule.PINNED, f"{node.id} is pinned")


def _check_items(op: EditOp, node: Node) -> None:
    added = [item for item in op.items or [] if item not in node.items]
    uncited = [item for item in added if not op.cites.get(item)]
    _require(not uncited, Rule.ITEMS_CITED, f"added items without cites: {uncited}")


def check_edit_op(tree: ContentTree, op: EditOp, facts: Mapping[str, str | None]) -> None:
    """Raise InvalidOp if `op` breaks a rule.

    `facts` maps every known fact id to the node it quotes (or None).
    """
    _require(bool(op.reason.strip()), Rule.NO_REASON, "every op needs a reason")
    _check_args(op)
    _check_cites_known(op, facts)
    ix = index(tree)

    if op.op == "rewrite_bullet":
        node = _node(ix, op.node_id)
        _require(node.kind == "bullet", Rule.REWRITE_TARGET, f"{node.id} is a {node.kind}")
        _not_pinned(node)
        _check_text(op, BULLET_TEXT_MAX)
    elif op.op == "add_bullet":
        parent = _node(ix, op.parent_id, "parent")
        _require(parent.kind == "entry", Rule.ADD_PARENT, f"{parent.id} is a {parent.kind}")
        _not_pinned(parent)
        _after_ok(ix, parent, op.after_id)
        _check_text(op, BULLET_TEXT_MAX)
        visible = [c for c in parent.children if c.kind == "bullet" and not c.hidden]
        basis = {fid for b in visible for fid in b.evidence}
        basis |= {fid for fid, nid in facts.items() if nid in {b.id for b in visible}}
        reused = sorted(set(op.cites["text"]) & basis)
        _require(not reused, Rule.ADD_DUPLICATE_BASIS,
                 f"facts {reused} already back a visible bullet in {parent.id}")  # fmt: skip
    elif op.op == "move":
        node = _node(ix, op.node_id)
        target = _node(ix, op.parent_id, "parent")
        _require(node.kind in ("bullet", "entry"), Rule.MOVE_TARGET,
                 f"tailoring can't move a {node.kind}")  # fmt: skip
        _not_pinned(node)
        here = ix.section_of(node.id)
        if node.kind == "bullet":
            ok = target.kind in ("entry", "section") and ix.section_of(target.id) == here
        else:
            ok = here is not None and target.id == here.id
        _require(ok, Rule.MOVE_SCOPE, f"{node.id} can't move to {target.id}")
        _after_ok(ix, target, op.after_id, moving=node.id)
    elif op.op == "hide":
        node = _node(ix, op.node_id)
        _require(node.kind in ("bullet", "entry"), Rule.HIDE_TARGET, f"can't hide a {node.kind}")
        _not_pinned(node)
    elif op.op == "rewrite_skills_row":
        node = _node(ix, op.node_id)
        _require(node.kind == "skills_row", Rule.SKILLS_TARGET, f"{node.id} is a {node.kind}")
        _not_pinned(node)
        _check_items(op, node)
    elif op.op == "rewrite_tech":
        node = _node(ix, op.node_id)
        _require(node.kind == "entry", Rule.TECH_TARGET, f"{node.id} is a {node.kind}")
        _not_pinned(node)
        _check_items(op, node)
    elif op.op == "rewrite_summary":
        node = _node(ix, op.node_id)
        section = ix.section_of(node.id)
        in_summary = section is not None and section.fields["type"] == "summary"
        _require(node.kind == "paragraph" and in_summary, Rule.SUMMARY_TARGET,
                 f"{node.id} isn't a paragraph in a summary section")  # fmt: skip
        _not_pinned(node)
        _check_text(op, SUMMARY_TEXT_MAX)
    else:  # suggest
        kind = (op.suggestion or {}).get("type")
        _require(isinstance(kind, str) and kind in SUGGESTION_TYPES, Rule.SUGGEST_SHAPE,
                 f"suggestion type must be one of {sorted(SUGGESTION_TYPES)}")  # fmt: skip


# --------------------------------------------------------------------------- studio ops


def _drop_allowed(ix: TreeIndex, node: Node, target: Node) -> bool:
    """STUDIO.md drop constraints, by kind."""
    if node.kind == "section":
        return target.kind == "document"
    if node.kind == "entry":
        here = ix.section_of(node.id)
        return (target.kind == "section" and here is not None
                and target.fields["type"] == here.fields["type"])  # fmt: skip
    if node.kind == "bullet":
        return target.kind in ("entry", "section")
    if node.kind == "contact":
        return target.kind == "header"
    if node.kind == "skills_row":
        return target.kind == "section" and target.fields["type"] == "skills"
    if node.kind == "paragraph":
        return target.kind == "section"
    if node.kind == "raw":
        return target.kind in ("document", "header", "section", "entry")
    return False


def _not_before_header(target: Node, after_id: str | None) -> None:
    _require(target.kind != "document" or after_id is not None, Rule.DROP_NOT_ALLOWED,
             "nothing goes before the header")  # fmt: skip


def _new_node_ok(parent_kind: str, node: NewNode) -> None:
    _require(node.kind in CHILDREN_ALLOWED[parent_kind] and node.kind not in ("document", "header"),
             Rule.INSERT_PARENT, f"a {parent_kind} can't contain a {node.kind}")  # fmt: skip
    for child in node.children:
        _new_node_ok(node.kind, child)


def check_studio_op(version: DocumentVersion, op: StudioOp, *, has_tex_parser: bool) -> None:
    """Raise InvalidOp if `op` breaks a studio rule (the user can do everything tailoring can't)."""
    ix = index(version.tree)
    root_id = version.tree.root.id
    if isinstance(op, MoveOp):
        node = _node(ix, op.node_id)
        target = _node(ix, op.parent_id, "parent")
        _require(node.id != root_id, Rule.ROOT_FIXED, "the document can't move")
        _require(node.kind != "header", Rule.HEADER_FIXED, "the header is fixed")
        _require(target.id not in subtree_ids(node), Rule.MOVE_INTO_SELF,
                 f"{node.id} can't move into itself")  # fmt: skip
        _require(_drop_allowed(ix, node, target), Rule.DROP_NOT_ALLOWED,
                 f"a {node.kind} can't go into {target.id}")  # fmt: skip
        _not_before_header(target, op.after_id)
        _after_ok(ix, target, op.after_id, moving=node.id)
    elif isinstance(op, EditFieldsOp):
        node = _node(ix, op.node_id)
        _require(node.id != root_id, Rule.ROOT_FIXED, "the document has no fields")
        if op.items is not None:
            _require(node.kind in ("skills_row", "entry"), Rule.ITEMS_KIND,
                     f"a {node.kind} has no items")  # fmt: skip
    elif isinstance(op, EditRunsOp):
        node = _node(ix, op.node_id)
        _require(
            node.kind in ("bullet", "paragraph"), Rule.RUNS_KIND, f"a {node.kind} has no text runs"
        )
    elif isinstance(op, InsertOp):
        parent = _node(ix, op.parent_id, "parent")
        _new_node_ok(parent.kind, op.node)
        if op.node.kind == "skills_row":
            _require(parent.fields.get("type") == "skills", Rule.INSERT_PARENT,
                     "skills rows go in a skills section")  # fmt: skip
        _not_before_header(parent, op.after_id)
        _after_ok(ix, parent, op.after_id)
    elif isinstance(op, DeleteOp):
        node = _node(ix, op.node_id)
        _require(node.id != root_id, Rule.ROOT_FIXED, "the document can't be deleted")
        _require(node.kind != "header", Rule.HEADER_FIXED, "the header can't be deleted")
    elif isinstance(op, FlagOp):
        node = _node(ix, op.node_id)
        _require(node.id != root_id, Rule.ROOT_FIXED, "the document can't be hidden or pinned")
        if op.op in ("hide", "unhide"):
            _require(node.kind != "header", Rule.HEADER_FIXED, "the header can't be hidden")
    elif isinstance(op, ReplaceTexOp):
        _require(has_tex_parser, Rule.NO_TEX_PARSER, "replace_tex needs the adapter's parser")
    elif isinstance(op, ChangeDecisionOp):
        pending = {c.op_id for c in version.changes if c.status == "pending"}
        _require(op.op_id in pending, Rule.CHANGE_NOT_PENDING, f"no pending change {op.op_id!r}")
    elif isinstance(op, SetStyleOp | SetAdapterOp):
        pass  # validated by rebuilding the StyleSpec in apply.py (Rule.INVALID_RESULT)
