// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/http";
import { noteOk, numberOk, withUnit } from "./answers";
import { Cards } from "./Cards";

const CARDS = [
  {
    id: "c1",
    type: "yes_no" as const,
    question: "Have you used Go, even in a side project?",
    why: "Lets us list it.",
    unit: null,
    key: "skill:go",
  },
  {
    id: "c2",
    type: "number" as const,
    question: "How many users?",
    why: "Adds a number.",
    unit: null,
    context: "Built the billing service",
    hint: "For example: users or teams.",
    key: "metric:r:n",
  },
];

beforeEach(() => {
  vi.spyOn(api, "getCards").mockResolvedValue({ cards: CARDS });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Cards", () => {
  it("lets a yes/no card take the user's own words, and sends them as the answer", async () => {
    const send = vi.spyOn(api, "answerCards").mockResolvedValue({ status: "running" });
    const user = userEvent.setup();
    render(<Cards runId="r1" />);
    await screen.findByText(CARDS[0]?.question ?? "");
    await user.click(screen.getByRole("button", { name: "Something else" }));
    await user.type(screen.getByLabelText(/own words/), "built a CLI in Go for a course");
    await user.click(screen.getByRole("button", { name: "Use this answer" }));
    await screen.findByText("How many users?");
    await user.type(screen.getByLabelText("Number"), "2000");
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Save" }).disabled).toBe(true);
    await user.selectOptions(screen.getByLabelText("Unit"), "users");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => {
      expect(send).toHaveBeenCalled();
    });
    expect(send).toHaveBeenCalledWith("r1", [
      { card_id: "c1", value: "built a CLI in Go for a course" },
      { card_id: "c2", value: "2000 users" },
    ]);
  });

  it("Skip all answers every remaining card with null (do not claim)", async () => {
    const send = vi.spyOn(api, "answerCards").mockResolvedValue({ status: "running" });
    const user = userEvent.setup();
    render(<Cards runId="r1" />);
    await screen.findByText(CARDS[0]?.question ?? "");
    await user.click(screen.getByRole("button", { name: "Skip all" }));
    await waitFor(() => {
      expect(send).toHaveBeenCalled();
    });
    expect(send).toHaveBeenCalledWith("r1", [
      { card_id: "c1", value: null },
      { card_id: "c2", value: null },
    ]);
  });

  it("shows Yes, No and Skip on a yes/no card", async () => {
    render(<Cards runId="r1" />);
    await screen.findByText(CARDS[0]?.question ?? "");
    for (const name of ["Yes", "No", "Something else", "Skip", "Skip all"]) {
      expect(screen.getByRole("button", { name })).toBeTruthy();
    }
  });

  it("lets a number card take a note, shows the bullet and the hint, and refuses -12", async () => {
    const send = vi.spyOn(api, "answerCards").mockResolvedValue({ status: "running" });
    const user = userEvent.setup();
    render(<Cards runId="r1" />);
    await screen.findByText(CARDS[0]?.question ?? "");
    await user.click(screen.getByRole("button", { name: "Yes" }));
    await screen.findByText("How many users?");
    expect(screen.getByText("Built the billing service")).toBeTruthy();
    expect(screen.getByText("For example: users or teams.")).toBeTruthy();
    await user.type(screen.getByLabelText("Number"), "-12");
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Save" }).disabled).toBe(true);
    await user.click(screen.getByRole("button", { name: "Something else" }));
    await user.type(screen.getByLabelText(/own words/), "about 12 teams");
    await user.click(screen.getByRole("button", { name: "Use this answer" }));
    await waitFor(() => {
      expect(send).toHaveBeenCalled();
    });
    expect(send).toHaveBeenCalledWith("r1", [
      { card_id: "c1", value: true },
      { card_id: "c2", value: "about 12 teams" },
    ]);
  });
});

describe("answer checks", () => {
  it("takes positive, sane numbers and plain notes", () => {
    expect(["12", "0.5", "1000000000"].every(numberOk)).toBe(true);
    expect(["-12", "0", "", "abc", "1e12"].some(numberOk)).toBe(false);
    expect(noteOk("about 12 teams")).toBe(true);
    expect([
      withUnit("40", "%"),
      withUnit("3", "x"),
      withUnit("500", "$"),
      withUnit("12", "teams"),
    ]).toEqual(["40%", "3x", "$500", "12 teams"]);
    expect(["", "   ", "-5 users", "x".repeat(301)].some(noteOk)).toBe(false);
  });
});

describe("KeywordPicker", () => {
  it("sends only the ticked terms, and nothing is ticked for the user", async () => {
    const picker = {
      id: "kw",
      type: "keywords" as const,
      question: "Which of these have you used?",
      why: "Ticked skills go into your skills section.",
      unit: null,
      key: "keywords",
      options: [
        { term: "Docker", requirement_id: "q_1", priority: "must" as const, gain: 5 },
        { term: "AWS", requirement_id: "q_2", priority: "nice" as const, gain: 2 },
      ],
    };
    vi.spyOn(api, "getCards").mockResolvedValue({ cards: [picker] });
    const send = vi.spyOn(api, "answerCards").mockResolvedValue({ status: "running" });
    const user = userEvent.setup();
    render(<Cards runId="r1" />);
    await screen.findByText(picker.question);
    expect(screen.getByRole("button", { name: "Tick the ones you have" })).toHaveProperty(
      "disabled",
      true,
    );
    await user.click(screen.getByRole("checkbox", { name: /Docker/ }));
    await user.click(screen.getByRole("button", { name: /Add 1 to my resume \(about \+5\)/ }));
    await waitFor(() => {
      expect(send).toHaveBeenCalledWith("r1", [{ card_id: "kw", value: ["Docker"] }]);
    });
  });
});
