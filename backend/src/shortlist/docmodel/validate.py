"""Rules for edit ops (tailoring) and studio ops (user), docs/DOCUMENT_MODEL.md.

Each rule has a code. `check_edit_op` / `check_studio_op` raise `InvalidOp` for the first rule an
op breaks, against the tree as it stands before that op. `apply.py` calls them op by op, so a
batch is checked against its own earlier ops. The API maps `InvalidOp` to `400 invalid_op` with
the op index and reason.

There is deliberately no edit op that writes a locked field (invariant 2), and none that deletes
(invariant 4). The one exception is `rewrite_headline`: the header's own text line (the title
the person presents, never an entry's job title), D-87. D-49 and D-50 record the rules beyond the spec's table.
"""

import re
from collections.abc import Collection, Mapping, Sequence
from enum import StrEnum

from shortlist.docmodel.kinds import SECTION_TYPES
from shortlist.docmodel.links import link_problem
from shortlist.docmodel.models import (
    CHILDREN_ALLOWED,
    ITEM_MAX,
    PARAGRAPH_SECTIONS,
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
    check_text,
)
from shortlist.docmodel.tree import TreeIndex, index, subtree_ids, walk

BULLET_TEXT_MAX = 300  # DOCUMENT_MODEL.md: rewrite_bullet text is 1-300 chars
SUMMARY_TEXT_MAX = 600  # D-49
TAILOR_ITEM_MAX = 60  # D-50: one skills/tech item written by tailoring
TAILOR_ITEMS_MAX = 40  # D-50: items in one row or tech list
SUGGEST_NOTE_MAX = 140  # D-50
SUGGEST_TITLE_MAX = 60  # D-50
HEADLINE_TEXT_MAX = 80  # D-87: a job title, not a sentence
BOLD_MARK = re.compile(r"\*\*(.+?)\*\*")

# The part of a node each edit op changes. One op per (node, aspect) per batch (D-50).
OP_ASPECT = {
    "rewrite_bullet": "text",
    "rewrite_summary": "text",
    "rewrite_headline": "text",
    "rewrite_skills_row": "items",
    "rewrite_tech": "items",
    "move": "position",
    "hide": "hidden",
}


class Rule(StrEnum):
    # Edit ops (tailoring)
    DUPLICATE_OP_ID = "duplicate_op_id"
    DUPLICATE_TARGET = "duplicate_target"  # one op per node and aspect, incl. pending changes
    UNKNOWN_NODE = "unknown_node"
    WRONG_ARGS = "wrong_args"  # an op carries arguments its type doesn't take, or lacks one
    NO_REASON = "no_reason"
    PINNED = "pinned"  # tailoring never touches a pinned node, its contents or its container
    CITES_TEXT = "cites_text"  # text-writing ops cite at least one fact
    CITES_UNKNOWN = "cites_unknown"  # every cited id is a known fact quoting an existing node
    CITES_OTHER_ENTRY = "cites_other_entry"  # no claim built from another job's facts
    TEXT_LENGTH = "text_length"
    REWRITE_TARGET = "rewrite_target"  # rewrite_bullet targets a bullet
    HEADLINE_TARGET = "headline_target"  # rewrite_headline targets the header's text line
    ADD_PARENT = "add_parent"  # add_bullet goes into an entry
    ADD_DUPLICATE_BASIS = "add_duplicate_basis"  # facts already behind a visible bullet there
    AFTER_NOT_SIBLING = "after_not_sibling"
    MOVE_TARGET = "move_target"  # tailoring moves bullets and entries only
    MOVE_SCOPE = "move_scope"  # bullets reorder within their parent; entries within their section
    HIDE_TARGET = "hide_target"  # bullets and entries only
    SKILLS_TARGET = "skills_target"
    TECH_TARGET = "tech_target"  # an entry that already has a tech list
    ITEMS_CITED = "items_cited"  # every added item cites a fact
    ITEMS_SHAPE = "items_shape"  # non-empty, short, unique, bounded count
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
    CHANGE_STALE = "change_stale"  # what a reject would restore into no longer exists
    INVALID_RESULT = "invalid_result"  # the op would produce an invalid tree or style
    LINK_SCHEME = "link_scheme"  # a link the user sets must be http(s), mailto or tel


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
    _require(
        after_id in siblings, Rule.AFTER_NOT_SIBLING, f"{after_id!r} isn't a child of {parent.id!r}"
    )


def plain_text(text: str) -> str:
    """The words a writer's text puts on the page: `**` markers removed, ends trimmed."""
    return BOLD_MARK.sub(r"\1", text).replace("**", "").strip()


def entry_of(ix: TreeIndex, node_id: str) -> str | None:
    """The entry a node belongs to (itself if it is one), or None."""
    current: str | None = node_id
    while current is not None:
        if ix.nodes[current].kind == "entry":
            return current
        current = ix.parent[current]
    return None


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
    "rewrite_headline": frozenset({"node_id", "text"}),
    "suggest": frozenset({"suggestion"}),
}
_EDIT_REQUIRED: dict[str, frozenset[str]] = {
    **_EDIT_ARGS,
    "add_bullet": frozenset({"parent_id", "text"}),
    "move": frozenset({"node_id", "parent_id"}),
}
_OPTIONAL_ARGS = ("node_id", "parent_id", "after_id", "text", "items", "suggestion")


def _check_args(op: EditOp) -> None:
    given = {a for a in _OPTIONAL_ARGS if getattr(op, a) is not None}
    extra = given - _EDIT_ARGS[op.op]
    missing = _EDIT_REQUIRED[op.op] - given
    _require(
        not extra and not missing,
        Rule.WRONG_ARGS,
        f"{op.op} takes {sorted(_EDIT_ARGS[op.op])}; extra {sorted(extra)}, "
        f"missing {sorted(missing)}",
    )
    if op.op == "suggest":
        _require(not op.cites, Rule.WRONG_ARGS, "suggest carries no cites")
    elif op.op in ("rewrite_bullet", "add_bullet", "rewrite_summary", "rewrite_headline"):
        _require(set(op.cites) <= {"text"}, Rule.WRONG_ARGS, f"{op.op} cites only under 'text'")
    elif op.op in ("move", "hide"):
        _require(not op.cites, Rule.WRONG_ARGS, f"{op.op} carries no cites")


def _check_cites_known(ix: TreeIndex, op: EditOp, facts: Mapping[str, str | None]) -> None:
    cited = {f for ids in op.cites.values() for f in ids}
    unknown = sorted(cited - set(facts))
    _require(not unknown, Rule.CITES_UNKNOWN, f"unknown fact ids {unknown}")
    dangling = sorted(f for f in cited if facts[f] is not None and facts[f] not in ix.nodes)
    _require(not dangling, Rule.CITES_UNKNOWN, f"facts {dangling} quote nodes that don't exist")


def _check_text(op: EditOp, limit: int) -> None:
    _require(bool(op.cites.get("text")), Rule.CITES_TEXT, f"{op.op} must cite facts for its text")
    text = plain_text(op.text or "")
    _require(1 <= len(text) <= limit, Rule.TEXT_LENGTH, f"text must be 1-{limit} characters")
    _safe_text(op.text or "", "text")


def _check_same_entry(
    ix: TreeIndex,
    fact_ids: Collection[str],
    facts: Mapping[str, str | None],
    target: str,
    *,
    allow_skills_rows: bool = True,
) -> None:
    """Facts behind a claim in an entry must come from that entry, or from places not tied to a
    job: context (no node), skills rows, summary paragraphs, or bullets sitting directly in the
    target's own section. Otherwise one job's claim could be written under another (D-50).
    """
    home = entry_of(ix, target)
    home_section = ix.section_of(target)
    foreign = []
    for fid in sorted(set(fact_ids)):
        quoted = facts[fid]
        if quoted is None:
            continue
        where = entry_of(ix, quoted)
        if where is not None:
            ok = where == home
        else:
            node = ix.nodes[quoted]
            section = ix.section_of(quoted)
            in_summary = section is not None and section.fields["type"] == "summary"
            ok = (
                (node.kind == "skills_row" and allow_skills_rows)
                or (node.kind == "paragraph" and in_summary)
                or (home_section is not None and section == home_section)
            )
        if not ok:
            foreign.append(fid)
    _require(not foreign, Rule.CITES_OTHER_ENTRY, f"facts {foreign} come from another entry")


def _pinned(ix: TreeIndex, node: Node, *, with_contents: bool = False) -> None:
    """A pinned node, anything inside a pinned node, and (for whole-node ops) a node holding a
    pinned node are all off limits to tailoring."""
    current: str | None = node.id
    while current is not None:
        _require(not ix.nodes[current].pinned, Rule.PINNED, f"{current} is pinned")
        current = ix.parent[current]
    if with_contents:
        inner = sorted(n.id for n in walk(node) if n.pinned)
        _require(not inner, Rule.PINNED, f"{node.id} holds pinned nodes {inner}")


def _safe_text(value: str, where: str) -> None:
    try:
        check_text(value, where, len(value) or 1)
    except ValueError as exc:
        raise InvalidOp(Rule.INVALID_RESULT, str(exc)) from exc


def _check_items(op: EditOp, node: Node) -> None:
    items = [i.strip() for i in op.items or []]
    for item in items:
        _safe_text(item, "item")
    _require(bool(items), Rule.ITEMS_SHAPE, "a row or tech list can't be emptied; hide the entry")
    _require(len(items) <= TAILOR_ITEMS_MAX, Rule.ITEMS_SHAPE, f"at most {TAILOR_ITEMS_MAX} items")
    _require(
        all(1 <= len(i) <= TAILOR_ITEM_MAX for i in items),
        Rule.ITEMS_SHAPE,
        f"items must be 1-{min(TAILOR_ITEM_MAX, ITEM_MAX)} characters",
    )
    folded = [i.casefold() for i in items]
    _require(len(folded) == len(set(folded)), Rule.ITEMS_SHAPE, "items must be unique")
    existing = {i.strip().casefold() for i in node.items}
    added = [i for i in items if i.casefold() not in existing]
    cites = {k.strip().casefold(): v for k, v in op.cites.items()}
    uncited = [i for i in added if not cites.get(i.casefold())]
    _require(not uncited, Rule.ITEMS_CITED, f"added items without cites: {uncited}")
    stray = sorted(set(cites) - {i.casefold() for i in added})
    _require(not stray, Rule.WRONG_ARGS, f"cites for items that aren't added: {stray}")


def _check_suggestion(tree: ContentTree, suggestion: Mapping[str, object] | None) -> None:
    s = dict(suggestion or {})
    kind = s.get("type")
    shapes: dict[str, set[str]] = {
        "section_order": {"type", "order"},
        "add_section": {"type", "section_type", "title"},
        "other": {"type", "note"},
    }
    _require(
        isinstance(kind, str) and kind in shapes and set(s) == shapes[kind],
        Rule.SUGGEST_SHAPE,
        f"suggestion must be one of {sorted(shapes)} with exactly its keys",
    )
    if kind == "section_order":
        sections = [c.id for c in tree.root.children if c.kind == "section"]
        order = s["order"]
        _require(
            isinstance(order, list)
            and sorted(map(str, order)) == sorted(sections)
            and len(order) == len(sections),
            Rule.SUGGEST_SHAPE,
            "order must list every section exactly once",
        )
    elif kind == "add_section":
        title = s["title"]
        _require(
            isinstance(s["section_type"], str)
            and s["section_type"] in SECTION_TYPES
            and isinstance(title, str)
            and 1 <= len(title.strip()) <= SUGGEST_TITLE_MAX,
            Rule.SUGGEST_SHAPE,
            "add_section needs a known section_type and a short title (no body text)",
        )
    else:
        note = s["note"]
        _require(
            isinstance(note, str) and 1 <= len(note.strip()) <= SUGGEST_NOTE_MAX,
            Rule.SUGGEST_SHAPE,
            f"note must be 1-{SUGGEST_NOTE_MAX} characters",
        )


def check_edit_op(
    tree: ContentTree,
    op: EditOp,
    facts: Mapping[str, str | None],
    *,
    taken: Collection[tuple[str, str]] = (),
) -> None:
    """Raise InvalidOp if `op` breaks a rule.

    `facts` maps every known fact id to the node it quotes (or None). `taken` holds the
    (node id, aspect) pairs already changed by this batch or by a pending change.
    """
    _require(bool(op.reason.strip()), Rule.NO_REASON, "every op needs a reason")
    _check_args(op)
    ix = index(tree)
    _check_cites_known(ix, op, facts)
    if op.op in OP_ASPECT:
        _require(
            (str(op.node_id), OP_ASPECT[op.op]) not in taken,
            Rule.DUPLICATE_TARGET,
            f"{op.node_id} already has a {OP_ASPECT[op.op]} change",
        )

    if op.op == "rewrite_bullet":
        node = _node(ix, op.node_id)
        _require(node.kind == "bullet", Rule.REWRITE_TARGET, f"{node.id} is a {node.kind}")
        _pinned(ix, node)
        _check_text(op, BULLET_TEXT_MAX)
        _check_same_entry(ix, op.cites.get("text", []), facts, node.id)
    elif op.op == "add_bullet":
        parent = _node(ix, op.parent_id, "parent")
        _require(parent.kind == "entry", Rule.ADD_PARENT, f"{parent.id} is a {parent.kind}")
        _pinned(ix, parent)
        _after_ok(ix, parent, op.after_id)
        _check_text(op, BULLET_TEXT_MAX)
        _check_same_entry(ix, op.cites.get("text", []), facts, parent.id)
        visible = {c.id for c in parent.children if c.kind == "bullet" and not c.hidden}
        basis = {fid for c in parent.children if c.id in visible for fid in c.evidence}
        basis |= {fid for fid, nid in facts.items() if nid in visible}
        reused = sorted(set(op.cites["text"]) & basis)
        _require(
            not reused,
            Rule.ADD_DUPLICATE_BASIS,
            f"facts {reused} already back a visible bullet in {parent.id}",
        )
    elif op.op == "move":
        node = _node(ix, op.node_id)
        target = _node(ix, op.parent_id, "parent")
        _require(
            node.kind in ("bullet", "entry"),
            Rule.MOVE_TARGET,
            f"tailoring can't move a {node.kind}",
        )
        _pinned(ix, node, with_contents=True)
        # Reorder only: a bullet stays under its own entry (D-50), an entry in its section.
        _require(
            target.id == ix.parent[node.id], Rule.MOVE_SCOPE, f"{node.id} can't move to {target.id}"
        )
        _after_ok(ix, target, op.after_id, moving=node.id)
    elif op.op == "hide":
        node = _node(ix, op.node_id)
        _require(node.kind in ("bullet", "entry"), Rule.HIDE_TARGET, f"can't hide a {node.kind}")
        _pinned(ix, node, with_contents=True)
    elif op.op == "rewrite_skills_row":
        node = _node(ix, op.node_id)
        _require(node.kind == "skills_row", Rule.SKILLS_TARGET, f"{node.id} is a {node.kind}")
        _pinned(ix, node)
        _check_items(op, node)
    elif op.op == "rewrite_tech":
        node = _node(ix, op.node_id)
        _require(
            node.kind == "entry" and bool(node.items),
            Rule.TECH_TARGET,
            f"{node.id} isn't an entry with a tech list (tailoring never adds one)",
        )
        _pinned(ix, node)
        _check_items(op, node)
        item_facts = [f for ids in op.cites.values() for f in ids]
        _check_same_entry(ix, item_facts, facts, node.id, allow_skills_rows=False)  # per job
    elif op.op == "rewrite_summary":
        node = _node(ix, op.node_id)
        section = ix.section_of(node.id)
        in_summary = section is not None and section.fields["type"] == "summary"
        _require(
            node.kind == "paragraph" and in_summary,
            Rule.SUMMARY_TARGET,
            f"{node.id} isn't a paragraph in a summary section",
        )
        _pinned(ix, node)
        _check_text(op, SUMMARY_TEXT_MAX)
    elif op.op == "rewrite_headline":
        node = _node(ix, op.node_id)
        _require(
            node.kind == "contact" and node.fields.get("type") == "text"
            and ix.nodes[ix.parent[node.id] or ""].kind == "header",
            Rule.HEADLINE_TARGET,
            f"{node.id} isn't the header's text line",
        )  # fmt: skip
        _pinned(ix, node)
        _check_text(op, HEADLINE_TEXT_MAX)
    else:  # suggest
        _check_suggestion(tree, op.suggestion)


# --------------------------------------------------------------------------- studio ops


def _drop_allowed(ix: TreeIndex, node: Node, target: Node) -> bool:
    """STUDIO.md drop constraints, by kind."""
    if node.kind == "section":
        return target.kind == "document"
    if node.kind == "entry":
        here = ix.section_of(node.id)
        return (
            target.kind == "section"
            and here is not None
            and target.fields["type"] == here.fields["type"]
        )
    if node.kind == "bullet":
        return target.kind in ("entry", "section")
    if node.kind == "contact":
        return target.kind == "header"
    if node.kind == "skills_row":
        return target.kind == "section" and target.fields["type"] == "skills"
    if node.kind == "paragraph":
        return target.kind == "section" and target.fields["type"] in PARAGRAPH_SECTIONS
    if node.kind == "raw":
        return target.kind in ("document", "header", "section", "entry")
    return False


def _not_before_header(target: Node, after_id: str | None) -> None:
    _require(
        target.kind != "document" or after_id is not None,
        Rule.DROP_NOT_ALLOWED,
        "nothing goes before the header",
    )


def _links_ok(runs: Sequence[Run], fields: Mapping[str, str]) -> None:
    urls = [r.url for r in runs if r.url is not None]
    if fields.get("url"):  # "" clears the link
        urls.append(fields["url"])
    for url in urls:
        problem = link_problem(url)
        _require(problem is None, Rule.LINK_SCHEME, problem or "")


def _new_links_ok(node: NewNode) -> None:
    _links_ok(node.runs, node.fields)
    for child in node.children:
        _new_links_ok(child)


def _new_node_ok(parent: Node, node: NewNode) -> None:
    _require(
        node.kind in CHILDREN_ALLOWED[parent.kind] and node.kind not in ("document", "header"),
        Rule.INSERT_PARENT,
        f"a {parent.kind} can't contain a {node.kind}",
    )
    if node.kind == "skills_row":
        _require(
            parent.fields.get("type") == "skills",
            Rule.INSERT_PARENT,
            "skills rows go in a skills section",
        )
    if node.kind == "paragraph":
        _require(
            parent.fields.get("type") in PARAGRAPH_SECTIONS,
            Rule.INSERT_PARENT,
            "paragraphs go in a summary or custom section",
        )
    for child in node.children:
        # A new child's parent is new too, so check kinds; its fields are checked when built.
        _require(
            child.kind in CHILDREN_ALLOWED[node.kind],
            Rule.INSERT_PARENT,
            f"a {node.kind} can't contain a {child.kind}",
        )


def _check_reject_target(ix: TreeIndex, version: DocumentVersion, op_id: str) -> None:
    change = next(c for c in version.changes if c.op_id == op_id)
    if change.op == "suggest" or change.node_id is None:
        return
    _require(change.node_id in ix.nodes, Rule.CHANGE_STALE, f"{change.node_id} no longer exists")
    if change.op == "move" and isinstance(change.before, dict):
        parent = change.before.get("parent_id")
        _require(
            isinstance(parent, str) and parent in ix.nodes,
            Rule.CHANGE_STALE,
            f"{change.node_id}'s original place no longer exists",
        )


def check_studio_op(version: DocumentVersion, op: StudioOp, *, has_tex_parser: bool) -> None:
    """Raise InvalidOp if `op` breaks a studio rule (the user can do everything tailoring can't)."""
    ix = index(version.tree)
    root_id = version.tree.root.id
    if isinstance(op, MoveOp):
        node = _node(ix, op.node_id)
        target = _node(ix, op.parent_id, "parent")
        _require(node.id != root_id, Rule.ROOT_FIXED, "the document can't move")
        _require(node.kind != "header", Rule.HEADER_FIXED, "the header is fixed")
        _require(
            target.id not in subtree_ids(node),
            Rule.MOVE_INTO_SELF,
            f"{node.id} can't move into itself",
        )
        _require(
            _drop_allowed(ix, node, target),
            Rule.DROP_NOT_ALLOWED,
            f"a {node.kind} can't go into {target.id}",
        )
        _not_before_header(target, op.after_id)
        _after_ok(ix, target, op.after_id, moving=node.id)
    elif isinstance(op, EditFieldsOp):
        node = _node(ix, op.node_id)
        _require(node.id != root_id, Rule.ROOT_FIXED, "the document has no fields")
        _links_ok([], op.fields)
        if op.items is not None:
            _require(
                node.kind in ("skills_row", "entry"), Rule.ITEMS_KIND, f"a {node.kind} has no items"
            )
    elif isinstance(op, EditRunsOp):
        node = _node(ix, op.node_id)
        _require(
            node.kind in ("bullet", "paragraph"), Rule.RUNS_KIND, f"a {node.kind} has no text runs"
        )
        _links_ok(op.runs, {})
    elif isinstance(op, InsertOp):
        parent = _node(ix, op.parent_id, "parent")
        _new_node_ok(parent, op.node)
        _new_links_ok(op.node)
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
        if op.op == "reject_change":
            _check_reject_target(ix, version, op.op_id)
    elif isinstance(op, SetStyleOp | SetAdapterOp):
        pass  # validated by rebuilding the StyleSpec in apply.py (Rule.INVALID_RESULT)
