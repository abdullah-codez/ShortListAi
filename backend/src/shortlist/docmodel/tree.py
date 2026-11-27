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


def _rebuild(node: Node, fn: Callable[[Node], Node]) -> Node:
    children = [_rebuild(c, fn) for c in node.children]
    return fn(node.model_copy(update={"children": children}))


def replace(tree: ContentTree, node_id: str, update: Callable[[Node], Node]) -> ContentTree:
    def fn(n: Node) -> Node:
        return update(n) if n.id == node_id else n

    return tree.model_copy(update={"root": _rebuild(tree.root, fn)})


def remove(tree: ContentTree, node_id: str) -> ContentTree:
    def fn(n: Node) -> Node:
        if any(c.id == node_id for c in n.children):
            return n.model_copy(update={"children": [c for c in n.children if c.id != node_id]})
        return n

    return tree.model_copy(update={"root": _rebuild(tree.root, fn)})


def insert(tree: ContentTree, parent_id: str, after_id: str | None, node: Node) -> ContentTree:
    """Insert `node` under `parent_id`, right after `after_id` (None = first child)."""

    def fn(n: Node) -> Node:
        if n.id != parent_id:
            return n
        children = list(n.children)
        at = 0 if after_id is None else [c.id for c in children].index(after_id) + 1
        children.insert(at, node)
        return n.model_copy(update={"children": children})

    return tree.model_copy(update={"root": _rebuild(tree.root, fn)})
