// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/http";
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
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => {
      expect(send).toHaveBeenCalled();
    });
    expect(send).toHaveBeenCalledWith("r1", [
      { card_id: "c1", value: "built a CLI in Go for a course" },
      { card_id: "c2", value: 2000 },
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
});
