"""Structural diff between two content trees (history view, change review, tests).

Nodes are matched by id, which never changes and is never reused, so the diff is exact.
"""

from dataclasses import dataclass
from typing import Literal

from shortlist.docmodel.models import ContentTree, Node
from shortlist.docmodel.tree import TreeIndex, index, walk

DiffKind = Literal["added", "removed", "moved", "changed", "hidden", "unhidden"]


@dataclass(frozen=True)
class NodeDiff:
    node_id: str
    kind: DiffKind
    detail: tuple[str, ...] = ()  # for "changed": which parts differ


_CONTENT = ("fields", "runs", "items", "latex", "pinned", "origin", "evidence")


def _moved(a: TreeIndex, b: TreeIndex, node_id: str) -> bool:
    """Parent changed, or order changed among the siblings both trees share (so inserting or
    deleting a neighbour isn't a move)."""
    pa, pb = a.parent[node_id], b.parent[node_id]
    if pa != pb:
        return True
    if pa is None or pb is None:
        return False
    old = [c.id for c in a.nodes[pa].children]
    new = [c.id for c in b.nodes[pb].children]
    shared_old = [i for i in old if i in set(new)]
    shared_new = [i for i in new if i in set(old)]
    return shared_old.index(node_id) != shared_new.index(node_id)


def _changed_parts(old: Node, new: Node) -> tuple[str, ...]:
    return tuple(part for part in _CONTENT if getattr(old, part) != getattr(new, part))


def diff_trees(old: ContentTree, new: ContentTree) -> list[NodeDiff]:
    """Differences from `old` to `new`, in `new` document order, then removals in `old` order.

    A node is "moved" when its parent changed or its order among shared siblings changed.
    """
    a, b = index(old), index(new)
    out: list[NodeDiff] = []
    for node in walk(new.root):
        before = a.get(node.id)
        if before is None:
            out.append(NodeDiff(node.id, "added"))
            continue
        if _moved(a, b, node.id):
            out.append(NodeDiff(node.id, "moved"))
        if before.hidden != node.hidden:
            out.append(NodeDiff(node.id, "hidden" if node.hidden else "unhidden"))
        parts = _changed_parts(before, node)
        if parts:
            out.append(NodeDiff(node.id, "changed", parts))
    out.extend(NodeDiff(n.id, "removed") for n in walk(old.root) if n.id not in b.nodes)
    return out
