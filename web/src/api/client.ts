/**
 * HTTP error handling for the API client (docs/API.md → Errors).
 *
 * Ported from v1 frontend/src/lib/api.ts@v1-final with its fixes (docs/MIGRATION_FROM_V1.md):
 * - U1: callers branch on a typed status and error code, never on message text. v1 looked for
 *   "limit reached" in a message the server never sent.
 * - U2: every error body shape becomes a readable message, never "[object Object]".
 *
 * The envelope and its codes are generated from the backend (`make types`). `code` is null
 * unless the body is our envelope carrying a code from the contract: a proxy page, FastAPI's
 * default bodies, or a code this client doesn't know all give null. The client never invents one.
 */

import type { ErrorBody, ErrorCode } from "./types.gen";

export type ParsedError = Omit<ErrorBody, "code"> & { code: ErrorCode | null };

// `satisfies` makes the compiler check this list against the generated union, both ways.
const ERROR_CODES = {
  invalid_input: true,
  latex_parse_error: true,
  invalid_op: true,
  unauthenticated: true,
  not_found: true,
  version_conflict: true,
  file_too_large: true,
  text_too_long: true,
  unsupported_file_type: true,
  replica_unsupported: true,
  not_ready: true,
  quota_exceeded: true,
  rate_limited: true,
  internal: true,
  model_unavailable: true,
  budget_exceeded: true,
  compile_failed: true,
} as const satisfies Record<ErrorCode, true>;

export function isErrorCode(value: unknown): value is ErrorCode {
  return typeof value === "string" && Object.hasOwn(ERROR_CODES, value);
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: ErrorCode | null;
  readonly detail: ErrorBody["detail"];

  constructor(status: number, body: ParsedError) {
    super(body.message);
    this.name = "ApiError";
    this.status = status;
    this.code = body.code;
    this.detail = body.detail;
  }

  /** The daily tailor quota is used up (`429 quota_exceeded`). */
  get limitReached(): boolean {
    return this.status === 429 && this.code === "quota_exceeded";
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function nonEmptyString(value: unknown): string | undefined {
  return typeof value === "string" && value.trim() !== "" ? value : undefined;
}

function messageFromFastApiDetail(detail: unknown): string | undefined {
  const text = nonEmptyString(detail);
  if (text !== undefined) return text;
  if (Array.isArray(detail)) {
    // Validation errors: [{loc, msg, type}, ...]
    const parts = detail
      .map((item) => (isRecord(item) ? nonEmptyString(item.msg) : nonEmptyString(item)))
      .filter((m): m is string => m !== undefined);
    return parts.length > 0 ? parts.join("; ") : undefined;
  }
  if (isRecord(detail)) {
    return nonEmptyString(detail.message) ?? nonEmptyString(detail.error);
  }
  return undefined;
}

/**
 * Normalise any error body into `{code, message, detail}`. Handles our envelope
 * (`{error: {code, message, detail}}`), FastAPI's own `{detail: string | object | array}`,
 * and anything else (falls back to `fallback`).
 */
export function parseErrorBody(data: unknown, fallback: string): ParsedError {
  if (isRecord(data) && isRecord(data.error)) {
    const { code, message, detail } = data.error;
    return {
      code: isErrorCode(code) ? code : null,
      message: nonEmptyString(message) ?? fallback,
      detail: isRecord(detail) ? detail : {},
    };
  }
  if (isRecord(data) && "detail" in data) {
    return { code: null, message: messageFromFastApiDetail(data.detail) ?? fallback, detail: {} };
  }
  return { code: null, message: fallback, detail: {} };
}

/** Build an `ApiError` from a failed response, whatever its body is (JSON or not). */
export async function errorFromResponse(response: Response): Promise<ApiError> {
  const fallback = `Request failed (${String(response.status)})`;
  let data: unknown = undefined;
  try {
    data = await response.json();
  } catch {
    // Not JSON (proxy error page, empty body): keep the fallback message.
  }
  return new ApiError(response.status, parseErrorBody(data, fallback));
}
