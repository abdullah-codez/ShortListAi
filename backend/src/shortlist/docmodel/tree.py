"""Read and rebuild helpers for content trees. Nodes are frozen, so edits rebuild the path."""

from collections.abc import Callable, Iterator
from dataclasses import dataclass

from shortlist.docmodel.models import ContentTree, Node


@dataclass(frozen=True)
class TreeIndex:
    nodes: dict[str, Node]
    parent: dict[str, str | None]

    def get(self, node_id: str | None) -> Node | None:
        return self.nodes.get(node_id) if node_id is not None else None

    def parent_of(self, node_id: str) -> Node | None:
        return self.get(self.parent.get(node_id))

    def section_of(self, node_id: str) -> Node | None:
        """The section a node sits in (itself if it is one), or None."""
        current: str | None = node_id
        while current is not None:
            node = self.nodes[current]
            if node.kind == "section":
                return node
            current = self.parent[current]
        return None

    def preceding_sibling(self, node_id: str) -> str | None:
        parent = self.parent_of(node_id)
        if parent is None:
            return None
        ids = [c.id for c in parent.children]
        at = ids.index(node_id)
        return ids[at - 1] if at > 0 else None


def walk(node: Node) -> Iterator[Node]:
    """Pre-order traversal."""
    yield node
    for child in node.children:
        yield from walk(child)


def index(tree: ContentTree) -> TreeIndex:
    nodes: dict[str, Node] = {}
    parent: dict[str, str | None] = {tree.root.id: None}
    for node in walk(tree.root):
        nodes[node.id] = node
        for child in node.children:
            parent[child.id] = node.id
    return TreeIndex(nodes, parent)


def subtree_ids(node: Node) -> set[str]:
    return {n.id for n in walk(node)}


class MissingNode(ValueError):
    """An edit named a node that isn't in the tree. Edits never silently do nothing."""


def _rebuild(node: Node, fn: Callable[[Node], Node]) -> Node:
    children = [_rebuild(c, fn) for c in node.children]
    return fn(node.model_copy(update={"children": children}))


def _require_ids(tree: ContentTree, *ids: str) -> None:
    present = {n.id for n in walk(tree.root)}
    missing = [i for i in ids if i not in present]
    if missing:
        raise MissingNode(f"not in the tree: {missing}")


def replace(tree: ContentTree, node_id: str, update: Callable[[Node], Node]) -> ContentTree:
    _require_ids(tree, node_id)

    def fn(n: Node) -> Node:
        return update(n) if n.id == node_id else n

    return tree.model_copy(update={"root": _rebuild(tree.root, fn)})


def remove(tree: ContentTree, node_id: str) -> ContentTree:
    _require_ids(tree, node_id)
    if node_id == tree.root.id:
        raise MissingNode("the root can't be removed")

    def fn(n: Node) -> Node:
        if any(c.id == node_id for c in n.children):
            return n.model_copy(update={"children": [c for c in n.children if c.id != node_id]})
        return n

    return tree.model_copy(update={"root": _rebuild(tree.root, fn)})


def insert(tree: ContentTree, parent_id: str, after_id: str | None, node: Node) -> ContentTree:
    """Insert `node` under `parent_id`, right after `after_id` (None = first child)."""
    _require_ids(tree, parent_id)
    parent = index(tree).nodes[parent_id]
    if after_id is not None and after_id not in {c.id for c in parent.children}:
        raise MissingNode(f"{after_id!r} isn't a child of {parent_id!r}")

    def fn(n: Node) -> Node:
        if n.id != parent_id:
            return n
        children = list(n.children)
        at = 0 if after_id is None else [c.id for c in children].index(after_id) + 1
        children.insert(at, node)
        return n.model_copy(update={"children": children})

    return tree.model_copy(update={"root": _rebuild(tree.root, fn)})
