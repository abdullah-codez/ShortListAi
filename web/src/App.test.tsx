// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { App } from "./App";

afterEach(() => {
  cleanup();
  localStorage.clear();
});

describe("App shell", () => {
  it("asks for a sign-in token before anything else", () => {
    render(<App />);
    expect(screen.getByRole("heading", { name: "Sign in" })).toBeTruthy();
  });
});
