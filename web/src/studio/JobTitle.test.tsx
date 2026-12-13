// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Node } from "../api/types.gen";
import { JobTitle } from "./JobTitle";

afterEach(cleanup);

const root = (headline?: string): Node => ({
  id: "doc",
  kind: "document",
  children: [
    {
      id: "header",
      kind: "header",
      fields: { name: "Sam Example" },
      children:
        headline === undefined
          ? []
          : [{ id: "c0", kind: "contact", fields: { type: "text", text: headline } }],
    },
  ],
});

describe("JobTitle", () => {
  it("sets the headline to the job's title, editable first", () => {
    const send = vi.fn();
    render(<JobTitle title="AI/ML Engineer" root={root("Junior ML Engineer")} send={send} />);
    fireEvent.change(screen.getByLabelText("Headline"), {
      target: { value: "Junior AI/ML Engineer" },
    });
    fireEvent.click(screen.getByText("Set headline"));
    expect(send).toHaveBeenCalledWith([
      {
        op: "edit_fields",
        node_id: "c0",
        fields: { type: "text", text: "Junior AI/ML Engineer" },
      },
    ]);
  });

  it("adds a headline when the resume has none", () => {
    const send = vi.fn();
    render(<JobTitle title="AI Engineer" root={root()} send={send} />);
    fireEvent.click(screen.getByText("Add headline"));
    expect(send).toHaveBeenCalledWith([
      expect.objectContaining({ op: "insert", parent_id: "header" }),
    ]);
  });

  it("says so when the title is already there", () => {
    render(<JobTitle title="AI Engineer" root={root("Junior AI Engineer")} send={vi.fn()} />);
    expect(screen.getByTestId("job-title-ok")).toBeTruthy();
  });
});
