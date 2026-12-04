// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Change, Node } from "../api/types.gen";
import { Outline } from "./Outline";
import { ChangesPanel, GapPanel } from "./Panels";

afterEach(cleanup);

const root: Node = {
  id: "doc",
  kind: "document",
  children: [
    {
      id: "header",
      kind: "header",
      fields: { name: "Alex Rivera" },
      children: [
        { id: "c1", kind: "contact", fields: { type: "email", text: "alex@example.com" } },
      ],
    },
    {
      id: "s1",
      kind: "section",
      fields: { title: "Experience", type: "experience" },
      children: [
        {
          id: "s1.e1",
          kind: "entry",
          fields: { title: "Engineer", org: "Acme", dates: "2020 – 2024" },
          children: [
            { id: "s1.e1.b1", kind: "bullet", runs: [{ text: "Built an API" }] },
            {
              id: "s1.e1.b2",
              kind: "bullet",
              runs: [{ text: "Cut latency by 40%" }],
              hidden: true,
            },
          ],
        },
      ],
    },
  ],
};

describe("Outline", () => {
  const setup = () => {
    const send = vi.fn();
    render(<Outline root={root} selected={null} select={() => undefined} send={send} />);
    return { send, user: userEvent.setup() };
  };

  it("edits a bullet in place and sends an edit_runs op", async () => {
    const { send, user } = setup();
    await user.click(screen.getByText("Built an API"));
    const box = screen.getByRole("textbox", { name: "text" });
    await user.clear(box);
    await user.type(box, "Built a billing API{Enter}");
    expect(send).toHaveBeenCalledWith([
      { op: "edit_runs", node_id: "s1.e1.b1", runs: [{ text: "Built a billing API" }] },
    ]);
  });

  it("shows a hidden bullet struck through, with a way to bring it back", async () => {
    const { send, user } = setup();
    await user.click(screen.getByRole("button", { name: "Show" }));
    expect(send).toHaveBeenCalledWith([{ op: "unhide", node_id: "s1.e1.b2" }]);
  });

  it("edits an entry field with edit_fields", async () => {
    const { send, user } = setup();
    await user.click(screen.getByText("Acme"));
    const box = screen.getByRole("textbox", { name: "org" });
    await user.clear(box);
    await user.type(box, "Acme Corp{Enter}");
    expect(send).toHaveBeenCalledWith([
      { op: "edit_fields", node_id: "s1.e1", fields: { org: "Acme Corp" } },
    ]);
  });
});

describe("ChangesPanel and GapPanel", () => {
  const change = (op_id: string, status: "pending" | "accepted" | "rejected"): Change => ({
    op_id,
    op: "rewrite_bullet",
    node_id: "s1.e1.b1",
    before: "Built an API",
    after: "Built a billing API",
    reason: "mirrors the job",
    status,
  });

  it("accepts one change, rejects another, and accepts all pending ones", async () => {
    const send = vi.fn();
    const user = userEvent.setup();
    render(
      <ChangesPanel
        changes={[change("e1", "pending"), change("e2", "pending"), change("e3", "accepted")]}
        send={send}
      />,
    );
    await user.click(screen.getAllByRole("button", { name: "Keep" })[0] as HTMLElement);
    expect(send).toHaveBeenLastCalledWith([{ op: "accept_change", op_id: "e1" }]);
    await user.click(screen.getAllByRole("button", { name: "Undo this change" })[1] as HTMLElement);
    expect(send).toHaveBeenLastCalledWith([{ op: "reject_change", op_id: "e2" }]);
    await user.click(screen.getByRole("button", { name: "Accept all" }));
    expect(send).toHaveBeenLastCalledWith([
      { op: "accept_change", op_id: "e1" },
      { op: "accept_change", op_id: "e2" },
    ]);
  });

  it("says plainly what the resume doesn't show, and that it never goes on the page", () => {
    render(
      <GapPanel
        coverage={{ must_met: 3, must_total: 5, nice_met: 0, nice_total: 1, over_pages: 1 }}
        note={{
          must: [{ requirement: "Kubernetes" }],
          nice: [],
          skipped: [{ requirement: "Have you used Go?" }],
        }}
      />,
    );
    expect(screen.getByText(/3 of 5 must-haves/)).toBeTruthy();
    expect(screen.getByText(/1 page\(s\) over/)).toBeTruthy();
    expect(screen.getByText("Kubernetes")).toBeTruthy();
    expect(screen.getByText(/never appears on your resume/)).toBeTruthy();
  });
});
