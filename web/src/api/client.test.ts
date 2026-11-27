import { describe, expect, it } from "vitest";

import { ApiError, errorFromResponse, isErrorCode, parseErrorBody } from "./client";

const json = (status: number, body: unknown): Response =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

describe("U1: typed errors, not message text", () => {
  it("flags the quota from status and code, whatever the message says", async () => {
    const err = await errorFromResponse(
      json(429, { error: { code: "quota_exceeded", message: "Come back tomorrow", detail: {} } }),
    );
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(429);
    expect(err.code).toBe("quota_exceeded");
    expect(err.limitReached).toBe(true);
    expect(err.message).toBe("Come back tomorrow");
  });

  it("ignores message text: 'limit reached' in a rate_limited 429 is not the quota", async () => {
    const err = await errorFromResponse(
      json(429, { error: { code: "rate_limited", message: "Daily limit reached", detail: {} } }),
    );
    expect(err.limitReached).toBe(false);
  });

  it("does not flag the quota for other errors", async () => {
    const conflict = await errorFromResponse(
      json(409, { error: { code: "version_conflict", message: "x", detail: { current: 3 } } }),
    );
    expect(conflict.limitReached).toBe(false);
    expect(conflict.detail).toEqual({ current: 3 });
  });

  it("never invents a code: unknown codes and non-envelope bodies give null", () => {
    expect(parseErrorBody({ error: { code: "made_up", message: "m" } }, "f").code).toBeNull();
    expect(parseErrorBody({ detail: [{ msg: "Field required" }] }, "f").code).toBeNull();
    expect(parseErrorBody({ detail: "Not found" }, "f").code).toBeNull();
    expect(isErrorCode("quota_exceeded")).toBe(true);
    expect(isErrorCode("toString")).toBe(false); // own keys only, not the prototype
  });
});

describe("U2: every body shape gives a readable message", () => {
  const fallback = "Request failed";

  it("reads FastAPI's string detail", () => {
    expect(parseErrorBody({ detail: "Not found" }, fallback).message).toBe("Not found");
  });

  it("joins FastAPI validation errors", () => {
    const body = {
      detail: [
        { loc: ["body", "jd"], msg: "Field required", type: "missing" },
        { loc: ["body", "x"], msg: "Too long", type: "string_too_long" },
      ],
    };
    expect(parseErrorBody(body, fallback)).toEqual({
      code: null,
      message: "Field required; Too long",
      detail: {},
    });
  });

  it("reads object details", () => {
    expect(parseErrorBody({ detail: { message: "Bad file" } }, fallback).message).toBe("Bad file");
    expect(parseErrorBody({ detail: { error: "Bad" } }, fallback).message).toBe("Bad");
  });

  it.each([
    null,
    undefined,
    42,
    "oops",
    [],
    {},
    { detail: {} },
    { detail: null },
    { detail: [{ x: 1 }] },
  ])("falls back for %j and never shows [object Object]", (body) => {
    const { message } = parseErrorBody(body, fallback);
    expect(message).toBe(fallback);
    expect(message).not.toContain("[object");
  });

  it("fills gaps in our own envelope", () => {
    expect(parseErrorBody({ error: { message: 5 } }, fallback)).toEqual({
      code: null,
      message: fallback,
      detail: {},
    });
    expect(
      parseErrorBody({ error: { code: "internal", message: "m", detail: [1] } }, fallback).detail,
    ).toEqual({});
  });

  it("handles a non-JSON body", async () => {
    const err = await errorFromResponse(new Response("<html>502</html>", { status: 502 }));
    expect(err.status).toBe(502);
    expect(err.message).toBe("Request failed (502)");
    expect(err.code).toBeNull();
  });
});
