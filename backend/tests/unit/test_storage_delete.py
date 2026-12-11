"""SupabaseStorage.delete_prefix removes nested objects (page images, versions), page by page
(SECURITY.md → Delete endpoints). The Storage REST API is faked with httpx.MockTransport."""

import json
from typing import Any

import httpx

from shortlist.store.storage import SupabaseStorage

# prefix -> one level of listing; a folder is an entry whose id is null
TREE: dict[str, list[dict[str, Any]]] = {
    "u/r": [{"name": "original.pdf", "id": "1"}, {"name": "pages", "id": None}],
    "u/r/pages": [{"name": f"{n}.png", "id": str(n)} for n in range(1, 4)],
}


def fake(page: int, deleted: list[list[str]], tree: dict[str, list[dict[str, Any]]]) -> Any:
    def handle(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if request.method == "POST" and "/object/list/" in request.url.path:
            items = tree.get(body["prefix"], [])
            return httpx.Response(200, json=items[body["offset"] : body["offset"] + page])
        if request.method == "DELETE":
            deleted.append(body["prefixes"])
            return httpx.Response(200, json=[])
        return httpx.Response(404)

    return handle


def storage(handler: Any) -> SupabaseStorage:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return SupabaseStorage("https://x.example", "k", client=client)


def test_delete_prefix_recurses_into_folders() -> None:
    deleted: list[list[str]] = []
    storage(fake(1000, deleted, TREE)).delete_prefix("uploads", "u/r")
    assert sorted([p for batch in deleted for p in batch]) == [
        "u/r/original.pdf", "u/r/pages/1.png", "u/r/pages/2.png", "u/r/pages/3.png",
    ]  # fmt: skip


def test_delete_prefix_pages_through_long_listings(monkeypatch: Any) -> None:
    monkeypatch.setattr(SupabaseStorage, "LIST_PAGE", 2)
    tree = {"u/d": [{"name": f"v{n}", "id": None} for n in range(3)]}
    for n in range(3):
        tree[f"u/d/v{n}"] = [{"name": f"f{i}", "id": "x"} for i in range(3)]
    deleted: list[list[str]] = []
    storage(fake(2, deleted, tree)).delete_prefix("outputs", "u/d")
    assert len([p for batch in deleted for p in batch]) == 9
    assert all(len(batch) <= 2 for batch in deleted)


def test_an_empty_prefix_deletes_nothing() -> None:
    deleted: list[list[str]] = []
    storage(fake(1000, deleted, {})).delete_prefix("uploads", "u/none")
    assert deleted == []
