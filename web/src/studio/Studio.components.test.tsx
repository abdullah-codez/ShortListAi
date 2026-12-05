// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Change, Node, StyleSpec } from "../api/types.gen";
import { Outline } from "./Outline";
import { ChangesPanel, GapPanel, StylePanel } from "./Panels";

afterEach(cleanup);

// jsdom has no layout: ProseMirror measures the caret to scroll it into view.
const noRects = (): DOMRectList => Object.assign([], { item: () => null });
Range.prototype.getClientRects = noRects;
Range.prototype.getBoundingClientRect = () => new DOMRect();
document.elementFromPoint = () => null;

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

/** The open editor, once it has focus (TipTap focuses it a tick after it mounts). */
async function editorBox(name: string): Promise<HTMLElement> {
  const box = await screen.findByRole("textbox", { name });
  await waitFor(() => {
    expect(document.activeElement).toBe(box);
  });
  return box;
}

describe("Outline", () => {
  const setup = () => {
    const send = vi.fn();
    render(<Outline root={root} selected={null} select={() => undefined} send={send} />);
    return { send, user: userEvent.setup() };
  };

  it("edits a bullet in place and sends an edit_runs op", async () => {
    const { send, user } = setup();
    await user.click(screen.getByText("Built an API"));
    await editorBox("text");
    await user.keyboard("{Control>}a{/Control}");
    await user.keyboard("Built a billing API{Enter}");
    expect(send).toHaveBeenCalledWith([
      { op: "edit_runs", node_id: "s1.e1.b1", runs: [{ text: "Built a billing API" }] },
    ]);
  });

  it("bolds and colours the selected text and keeps the marks on save", async () => {
    const { send, user } = setup();
    await user.click(screen.getByText("Built an API"));
    await editorBox("text");
    await user.keyboard("{Control>}a{/Control}");
    await user.click(screen.getByRole("button", { name: "Bold" }));
    await user.click(screen.getByRole("button", { name: "Colour navy" }));
    await user.keyboard("{Enter}");
    expect(send).toHaveBeenCalledWith([
      {
        op: "edit_runs",
        node_id: "s1.e1.b1",
        runs: [{ text: "Built an API", bold: true, color: "navy" }],
      },
    ]);
  });

  it("makes the selected text Subtitle", async () => {
    const { send, user } = setup();
    await user.click(screen.getByText("Built an API"));
    await editorBox("text");
    await user.keyboard("{Control>}a{/Control}");
    await user.click(screen.getByRole("button", { name: "Subtitle" }));
    await user.keyboard("{Enter}");
    expect(send).toHaveBeenCalledWith([
      { op: "edit_runs", node_id: "s1.e1.b1", runs: [{ text: "Built an API", color: "subtitle" }] },
    ]);
  });

  it("sends nothing when the text didn't change, or on Escape", async () => {
    const { send, user } = setup();
    await user.click(screen.getByText("Built an API"));
    await editorBox("text");
    await user.keyboard("{Enter}");
    await user.click(screen.getByText("Built an API"));
    await editorBox("text");
    await user.keyboard(" more{Escape}");
    expect(send).not.toHaveBeenCalled();
    expect(screen.getByText("Built an API")).toBeTruthy();
  });

  it("refuses a link that isn't web, email or phone", async () => {
    const { user } = setup();
    await user.click(screen.getByText("Built an API"));
    await editorBox("text");
    await user.keyboard("{Control>}a{/Control}");
    await user.click(screen.getByRole("button", { name: "Link" }));
    await user.type(screen.getByRole("textbox", { name: "Link address" }), "javascript:alert(1)");
    expect(screen.getByRole("button", { name: "Apply" })).toHaveProperty("disabled", true);
    expect(screen.getByText(/web, email or phone/)).toBeTruthy();
  });

  it("shows a bullet's marks in the outline", () => {
    const formatted: Node = {
      ...root,
      children: [
        {
          id: "s9",
          kind: "section",
          fields: { title: "Projects", type: "projects" },
          children: [
            {
              id: "s9.b1",
              kind: "bullet",
              runs: [{ text: "Shipped " }, { text: "v2", bold: true, color: "teal" }],
            },
          ],
        },
      ],
    };
    render(<Outline root={formatted} selected={null} select={() => undefined} send={vi.fn()} />);
    const v2 = screen.getByText("v2");
    expect(v2.style.fontWeight).toBe("600");
    expect(v2.style.color).toBe("rgb(15, 118, 110)");
  });

  it("shows a hidden bullet struck through, with a way to bring it back", async () => {
    const { send, user } = setup();
    await user.click(screen.getByRole("button", { name: "Show" }));
    expect(send).toHaveBeenCalledWith([{ op: "unhide", node_id: "s1.e1.b2" }]);
  });

  it("sets, refuses and clears a contact's link", async () => {
    const { send, user } = setup();
    await user.click(screen.getByRole("button", { name: "Edit email link" }));
    const box = screen.getByRole("textbox", { name: "email link" });
    await user.type(box, "javascript:alert(1){Enter}");
    expect(screen.getByText(/web, email or phone/)).toBeTruthy();
    expect(send).not.toHaveBeenCalled();
    await user.clear(box);
    await user.type(box, "https://alex.example.com{Enter}");
    expect(send).toHaveBeenLastCalledWith([
      { op: "edit_fields", node_id: "c1", fields: { url: "https://alex.example.com" } },
    ]);
  });

  it("clears a contact's link with an empty box", async () => {
    const send = vi.fn();
    const user = userEvent.setup();
    const linked: Node = structuredClone(root);
    const contact = linked.children?.[0]?.children?.[0];
    if (contact?.fields) contact.fields.url = "https://old.example.com";
    render(<Outline root={linked} selected={null} select={() => undefined} send={send} />);
    await user.click(screen.getByRole("button", { name: "Edit email link" }));
    await user.clear(screen.getByRole("textbox", { name: "email link" }));
    await user.keyboard("{Enter}");
    expect(send).toHaveBeenCalledWith([{ op: "edit_fields", node_id: "c1", fields: { url: "" } }]);
  });

  it("shows the automatic link of a contact that has none", () => {
    setup();
    expect(screen.getByText("↗ mailto:alex@example.com (automatic)")).toBeTruthy();
  });

  it("adds a bullet only once it has text, after the last bullet", async () => {
    const { send, user } = setup();
    await user.click(screen.getByRole("button", { name: "+ Add bullet" }));
    await editorBox("new bullet");
    await user.keyboard("{Enter}"); // empty: nothing is sent
    expect(send).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "+ Add bullet" }));
    await editorBox("new bullet");
    await user.keyboard("Led the launch{Enter}");
    expect(send).toHaveBeenCalledWith([
      {
        op: "insert",
        parent_id: "s1.e1",
        after_id: "s1.e1.b2",
        node: { kind: "bullet", runs: [{ text: "Led the launch" }] },
      },
    ]);
  });

  it("adds a line to a section of plain lines", async () => {
    const lines: Node = {
      id: "doc",
      kind: "document",
      children: [
        {
          id: "s5",
          kind: "section",
          fields: { title: "Badges", type: "custom" },
          children: [
            { id: "s5.p1", kind: "paragraph", runs: [{ text: "Cloud Practitioner", bold: true }] },
          ],
        },
      ],
    };
    const send = vi.fn();
    const user = userEvent.setup();
    render(<Outline root={lines} selected={null} select={() => undefined} send={send} />);
    expect(screen.queryByRole("button", { name: "+ Add bullet" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "+ Add line" }));
    await editorBox("new line");
    await user.keyboard("Data Basics{Enter}");
    expect(send).toHaveBeenCalledWith([
      {
        op: "insert",
        parent_id: "s5",
        after_id: "s5.p1",
        node: { kind: "paragraph", runs: [{ text: "Data Basics" }] },
      },
    ]);
  });

  it("deletes a bullet only after a confirm", async () => {
    const { send, user } = setup();
    await user.click(screen.getAllByRole("button", { name: "Delete bullet" })[0] as HTMLElement);
    await user.click(screen.getByRole("button", { name: "No" }));
    expect(send).not.toHaveBeenCalled();
    await user.click(screen.getAllByRole("button", { name: "Delete bullet" })[0] as HTMLElement);
    await user.click(screen.getByRole("button", { name: "Yes" }));
    expect(send).toHaveBeenCalledWith([{ op: "delete", node_id: "s1.e1.b1" }]);
  });

  it("adds a field to an entry and removes one by emptying it", async () => {
    const { send, user } = setup();
    await user.selectOptions(screen.getByRole("combobox", { name: "Add a field" }), "location");
    const box = screen.getByRole("textbox", { name: "location" });
    await user.type(box, "Austin, TX{Enter}");
    expect(send).toHaveBeenLastCalledWith([
      { op: "edit_fields", node_id: "s1.e1", fields: { location: "Austin, TX" } },
    ]);
    await user.click(screen.getByText("Acme"));
    await user.clear(screen.getByRole("textbox", { name: "org" }));
    await user.keyboard("{Enter}");
    expect(send).toHaveBeenLastCalledWith([
      { op: "edit_fields", node_id: "s1.e1", fields: { org: "" } },
    ]);
  });

  it("deletes an entry and a section only after a confirm", async () => {
    const { send, user } = setup();
    await user.click(screen.getByRole("button", { name: "Delete entry" }));
    await user.click(screen.getByRole("button", { name: "Yes" }));
    expect(send).toHaveBeenLastCalledWith([{ op: "delete", node_id: "s1.e1" }]);
    await user.click(screen.getByRole("button", { name: "Delete section" }));
    await user.click(screen.getByRole("button", { name: "No" }));
    expect(send).toHaveBeenCalledTimes(1);
  });

  it("adds an entry with the parts the user turns on", async () => {
    const { send, user } = setup();
    await user.click(screen.getByRole("button", { name: "+ Add entry" }));
    const add = screen.getByRole("button", { name: "Add entry" });
    expect(add).toHaveProperty("disabled", true); // nothing typed: nothing to add
    await user.click(screen.getByRole("button", { name: "+ Dates" }));
    await user.type(screen.getByRole("textbox", { name: "Title" }), "Volunteer Tutor");
    await user.type(screen.getByRole("textbox", { name: "Dates" }), "2019");
    await user.type(screen.getByRole("textbox", { name: "First bullet" }), "Taught algebra");
    await user.click(add);
    expect(send).toHaveBeenCalledWith([
      {
        op: "insert",
        parent_id: "s1",
        after_id: "s1.e1",
        node: {
          kind: "entry",
          fields: { title: "Volunteer Tutor", dates: "2019" },
          children: [{ kind: "bullet", runs: [{ text: "Taught algebra" }] }],
        },
      },
    ]);
  });

  it("adds a section of plain lines after the last section", async () => {
    const { send, user } = setup();
    await user.click(screen.getByRole("button", { name: "+ Add section" }));
    await user.type(screen.getByRole("textbox", { name: "Section heading" }), "Interests");
    await user.click(screen.getByRole("radio", { name: "Plain lines" }));
    await user.type(screen.getByRole("textbox", { name: "First line" }), "Chess, hiking");
    await user.click(screen.getByRole("button", { name: "Add section" }));
    expect(send).toHaveBeenCalledWith([
      {
        op: "insert",
        parent_id: "doc",
        after_id: "s1",
        node: {
          kind: "section",
          fields: { title: "Interests", type: "custom" },
          children: [{ kind: "paragraph", runs: [{ text: "Chess, hiking" }] }],
        },
      },
    ]);
  });

  it("switches an entry's bullets to numbers and back", async () => {
    const { send, user } = setup();
    await user.click(screen.getByRole("button", { name: "Number the bullets" }));
    expect(send).toHaveBeenLastCalledWith([
      { op: "edit_fields", node_id: "s1.e1", fields: { list: "number" } },
    ]);
    cleanup();
    const numbered: Node = structuredClone(root);
    const entry = numbered.children?.[1]?.children?.[0];
    if (entry?.fields) entry.fields.list = "number";
    render(<Outline root={numbered} selected={null} select={() => undefined} send={send} />);
    await user.click(screen.getByRole("button", { name: "Use bullets" }));
    expect(send).toHaveBeenLastCalledWith([
      { op: "edit_fields", node_id: "s1.e1", fields: { list: "" } },
    ]);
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

  it("renames a section heading", async () => {
    const { send, user } = setup();
    await user.click(screen.getByRole("button", { name: "Edit heading" }));
    const box = screen.getByRole("textbox", { name: "heading" });
    await user.clear(box);
    await user.type(box, "Work{Enter}");
    expect(send).toHaveBeenCalledWith([
      { op: "edit_fields", node_id: "s1", fields: { title: "Work" } },
    ]);
  });

  it("styles a heading: bold off, Subtitle, a colour, back to the template", async () => {
    const { send, user } = setup();
    await user.click(screen.getByRole("button", { name: "Edit heading" }));
    await user.click(screen.getByRole("button", { name: "Bold: as the template" }));
    expect(send).toHaveBeenLastCalledWith([
      { op: "edit_fields", node_id: "s1", styles: { title: { bold: true } } },
    ]);
    await user.click(screen.getByRole("button", { name: "Subtitle" }));
    expect(send).toHaveBeenLastCalledWith([
      { op: "edit_fields", node_id: "s1", styles: { title: { color: "subtitle" } } },
    ]);
    await user.click(screen.getByRole("button", { name: "Colour navy" }));
    expect(send).toHaveBeenLastCalledWith([
      { op: "edit_fields", node_id: "s1", styles: { title: { color: "navy" } } },
    ]);
    // the box keeps focus: the style buttons don't close it
    expect(screen.getByRole("textbox", { name: "heading" })).toBeTruthy();
  });

  it("shows a styled field in its style and cycles bold through on, off, template", async () => {
    const styled: Node = {
      ...root,
      children: [
        {
          id: "header",
          kind: "header",
          fields: { name: "Alex Rivera" },
          field_styles: { name: { bold: false, color: "subtitle" } },
          children: [],
        },
      ],
    };
    const send = vi.fn();
    const user = userEvent.setup();
    render(<Outline root={styled} selected={null} select={() => undefined} send={send} />);
    const name = screen.getByRole("button", { name: "Edit name" });
    expect(name.style.fontWeight).toBe("400");
    expect(name.style.color).toBe("rgb(102, 102, 102)");
    await user.click(name);
    await user.click(screen.getByRole("button", { name: "Bold: off" }));
    expect(send).toHaveBeenLastCalledWith([
      { op: "edit_fields", node_id: "header", styles: { name: { color: "subtitle" } } },
    ]);
  });

  it("styles an entry's dates and a contact", async () => {
    const { send, user } = setup();
    await user.click(screen.getByText("2020 – 2024"));
    await user.click(screen.getByRole("button", { name: "Italic: as the template" }));
    expect(send).toHaveBeenLastCalledWith([
      { op: "edit_fields", node_id: "s1.e1", styles: { dates: { italic: true } } },
    ]);
    await user.keyboard("{Escape}");
    await user.click(screen.getByText("alex@example.com"));
    await user.click(screen.getByRole("button", { name: "Underline" }));
    expect(send).toHaveBeenLastCalledWith([
      { op: "edit_fields", node_id: "c1", styles: { text: { underline: true } } },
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

describe("StylePanel", () => {
  it("sets the space between entries to zero from its slider", () => {
    const send = vi.fn();
    const style = {
      adapter: "generic",
      page: { margins_pt: { top: 36, bottom: 36, left: 36, right: 36 } },
      fonts: { base_size_pt: 10, body: { family: "latin-modern-roman" } },
      spacing: { line_spread: 1, section_gap_pt: 6, entry_gap_pt: 4 },
      heading: { space_after_pt: 3 },
      bullets: { item_sep_pt: 1 },
    } as unknown as StyleSpec;
    render(<StylePanel style={style} send={send} disabled={false} />);
    const slider = screen.getByRole("slider", { name: "Between entries" });
    fireEvent.change(slider, { target: { value: "0" } });
    fireEvent.mouseUp(slider);
    expect(send).toHaveBeenCalledWith([
      { op: "set_style", style: { spacing: { entry_gap_pt: 0 } } },
    ]);
  });
});
