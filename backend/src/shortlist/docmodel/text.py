"""Plain text of nodes and trees, for search-style checks (corpus validation, fact anchoring)."""

from shortlist.docmodel.models import ContentTree, Node
from shortlist.docmodel.tree import walk

# Fields that hold words rather than structure. `type` and `url` are structure.
_TEXT_FIELDS = ("name", "text", "title", "org", "location", "dates", "subtitle", "label")


def node_text(node: Node) -> str:
    """The words a single node shows (not its children), joined with spaces."""
    parts = [node.fields[f] for f in _TEXT_FIELDS if node.fields.get(f)]
    if node.runs:
        parts.append("".join(run.text for run in node.runs))
    parts.extend(node.items)
    if node.latex is not None:
        parts.append(node.latex)
    return " ".join(parts)


def tree_text(tree: ContentTree, *, include_hidden: bool = True) -> str:
    """All node text, one node per line, in document order."""
    lines = []
    hidden: set[str] = set()
    for node in walk(tree.root):
        if node.hidden:
            hidden.add(node.id)
        if not include_hidden and (node.hidden or node.id in hidden):
            hidden.update(c.id for c in node.children)
            continue
        text = node_text(node)
        if text:
            lines.append(text)
    return "\n".join(lines)
