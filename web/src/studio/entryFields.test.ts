import { describe, expect, it } from "vitest";
import type { Node } from "../api/types.gen";
import { filled, mergeUp } from "./entryFields";

describe("entry fields", () => {
  it("keeps only fields with text", () => {
    expect(filled({ title: " Tutor ", dates: "  ", url: "" })).toEqual({ title: "Tutor" });
  });

  it("merges an entry into the one above: bullets move, text joins, then it goes", () => {
    const above: Node = {
      id: "e1",
      kind: "entry",
      fields: { title: "Paper Planner", location: "Internship ·", url: "https://a.example" },
      items: ["Python"],
      children: [{ id: "e1.b1", kind: "bullet", runs: [{ text: "One" }] }],
    };
    const node: Node = {
      id: "e2",
      kind: "entry",
      fields: { location: "Northwind", org: "Labs", url: "https://b.example" },
      items: ["Go"],
      children: [
        { id: "e2.b1", kind: "bullet", runs: [{ text: "Two" }] },
        { id: "e2.b2", kind: "bullet", runs: [{ text: "Three" }] },
      ],
    };
    expect(mergeUp(node, above)).toEqual([
      { op: "move", node_id: "e2.b1", parent_id: "e1", after_id: "e1.b1" },
      { op: "move", node_id: "e2.b2", parent_id: "e1", after_id: "e2.b1" },
      {
        op: "edit_fields",
        node_id: "e1",
        fields: { org: "Labs", location: "Internship · Northwind" },
        items: ["Python", "Go"],
      },
      { op: "delete", node_id: "e2" },
    ]);
  });
});
