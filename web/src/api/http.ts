/**
 * The typed calls the app makes (docs/API.md). Every call carries the bearer token from
 * localStorage (`shortlist.token`; `make dev-token` prints one until Supabase sign-in lands).
 * Errors become `ApiError` (client.ts), so screens branch on `status` and `code`, never on text.
 */

import { ApiError, errorFromResponse } from "./client";
import type { Change, DocumentVersion, FieldStyle, LayoutMap, Run, StyleSpec } from "./types.gen";

export const TOKEN_KEY = "shortlist.token";

export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setToken(token: string | null): void {
  try {
    if (token === null) localStorage.removeItem(TOKEN_KEY);
    else localStorage.setItem(TOKEN_KEY, token);
  } catch {
    // Storage blocked: the app asks for the token again next time.
  }
}

export type ResumeStatus = "ingesting" | "ready" | "needs_review" | "unsupported" | "failed";

export interface ResumeRow {
  resume_id: string;
  filename: string;
  status: ResumeStatus;
  tier: string | null;
  created_at: string;
}

export interface ResumeInfo {
  resume_id: string;
  status: ResumeStatus;
  tier: string | null;
  base_document_id: string | null;
}

export interface Review {
  status: ResumeStatus;
  tier: string | null;
  original_pages: string[];
  replica_pages: string[];
  replica_ready: boolean;
  reasons: string[];
  missing_lines: string[];
  fonts_substituted: string[];
  can_accept: boolean;
  base_document_id: string | null;
}

export type RunStatus = "queued" | "running" | "awaiting_cards" | "done" | "failed";

export interface Coverage {
  must_met: number;
  must_total: number;
  nice_met: number;
  nice_total: number;
  pages?: number;
  target_pages?: number;
  over_pages?: number;
  hidden?: number;
  tightened?: number;
}

export interface GapLine {
  requirement: string;
  suggestion?: string;
}

export interface GapNote {
  must: GapLine[];
  nice: GapLine[];
  skipped: GapLine[];
}

/** One JD requirement checked against the resume text (backend tailor/ats.py, D-85). */
export interface KeywordHit {
  requirement_id: string;
  requirement: string;
  priority: "must" | "nice";
  /** The posting's own wording. */
  terms: string[];
  found: "exact" | "equivalent" | "missing";
  /** The terms that appear verbatim in the resume (what the preview highlights). */
  matched: string[];
}

/** The ATS match score: 80% keyword match, 20% parseability. */
export interface AtsScore {
  score: number;
  keyword_score: number | null;
  parse_score: number;
  must_found: number;
  must_total: number;
  nice_found: number;
  nice_total: number;
  unscored: number;
  keywords: KeywordHit[];
  sections: Record<string, boolean>;
  contact: Record<string, boolean>;
  title?: string | null; // the posting's job title (D-87), when known
  title_found?: boolean | null;
}

export interface AtsMatch {
  before: AtsScore;
  after?: AtsScore;
}

export interface RunInfo {
  run_id: string;
  status: RunStatus;
  stage: string | null;
  document_id: string | null;
  coverage: Coverage | null;
  /** `before` once the job description is read; `after` too when the run is done. */
  ats?: AtsMatch | null;
  // The role check (D-87): `different` means the resume is for another field than the job.
  role?: {
    relation: "same" | "related" | "different";
    posting_title: string | null;
    action: string;
  } | null;
  gap_note: GapNote | null;
  error: { code: string; message: string } | null;
  cost_usd: number;
}

export interface CardInfo {
  id: string;
  type: "yes_no" | "number" | "short_text" | "keywords";
  question: string;
  why: string;
  unit: string | null;
  /** Metric and ownership cards: the bullet asked about, as written. */
  context?: string | null;
  /** A generic example of an answer. */
  hint?: string | null;
  key: string;
  /** The keyword picker (D-88): the posting's terms the resume doesn't show yet. */
  options?: KeywordOption[];
}

export interface KeywordOption {
  term: string;
  requirement_id: string;
  priority: "must" | "nice";
  /** ATS match points ticking this term alone adds. */
  gain: number;
}

/** null: skipped; a list: the terms ticked in the keyword picker. */
export type CardValue = string | number | boolean | string[] | null;

export interface DocumentRow {
  id: string;
  resume_id: string;
  kind: "base" | "tailored";
  run_id: string | null;
  current_version: number;
  created_at: string;
}

export type DocumentView = DocumentVersion & {
  pdf_url: string | null;
  layout_map: LayoutMap | null;
  compile_status: string;
};

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  const token = getToken();
  if (token !== null) headers.Authorization = `Bearer ${token}`;
  let payload: BodyInit | undefined;
  if (body instanceof FormData) {
    payload = body;
  } else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  const init: RequestInit = { method, headers };
  if (payload !== undefined) init.body = payload;
  const response = await fetch(path, init);
  if (!response.ok) throw await errorFromResponse(response);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const api = {
  listResumes: () => call<ResumeRow[]>("GET", "/v1/resumes"),
  getResume: (id: string) => call<ResumeInfo>("GET", `/v1/resumes/${id}`),
  review: (id: string) => call<Review>("GET", `/v1/resumes/${id}/review`),
  accept: (id: string) => call<{ status: string }>("POST", `/v1/resumes/${id}/accept`),
  template: (id: string, preset: string) =>
    call<{ status: string; base_document_id: string }>("POST", `/v1/resumes/${id}/template`, {
      adapter: "generic",
      preset,
    }),
  upload: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return call<{ resume_id: string }>("POST", "/v1/resumes", form);
  },
  createRun: (resumeId: string, jd: string, context: string) =>
    call<{ run_id: string }>("POST", "/v1/tailor-runs", {
      resume_id: resumeId,
      jd_text: jd,
      ...(context.trim() === "" ? {} : { context_text: context }),
    }),
  getRun: (id: string) => call<RunInfo>("GET", `/v1/tailor-runs/${id}`),
  getCards: (id: string) => call<{ cards: CardInfo[] }>("GET", `/v1/tailor-runs/${id}/cards`),
  answerCards: (id: string, answers: { card_id: string; value: CardValue }[]) =>
    call<{ status: string }>("POST", `/v1/tailor-runs/${id}/cards`, { answers }),
  listDocuments: () => call<DocumentRow[]>("GET", "/v1/documents"),
  getDocument: (id: string, version?: number) =>
    call<DocumentView>(
      "GET",
      `/v1/documents/${id}${version === undefined ? "" : `?version=${String(version)}`}`,
    ),
  patch: (id: string, baseVersion: number, ops: StudioOp[]) =>
    call<{ version: number }>("PATCH", `/v1/documents/${id}`, { base_version: baseVersion, ops }),
  revert: (id: string, toVersion: number) =>
    call<{ version: number }>("POST", `/v1/documents/${id}/revert`, { to_version: toVersion }),
  latex: (id: string, version?: number) =>
    call<{ tex: string }>(
      "GET",
      `/v1/documents/${id}/latex${version === undefined ? "" : `?version=${String(version)}`}`,
    ),
  exportPath: (id: string, format: "pdf" | "tex") => `/v1/documents/${id}/export?format=${format}`,
};

/** A node the studio inserts: the server gives it and its children ids. */
export interface NewNode {
  kind: "section" | "entry" | "bullet" | "paragraph" | "contact"; // contact: a headline (D-87)
  fields?: Record<string, string>;
  runs?: Run[];
  children?: NewNode[];
}

/** The studio ops the app sends (types.gen.ts has the full union; these are the ones it uses). */
export type StudioOp =
  | { op: "move"; node_id: string; parent_id: string; after_id: string | null }
  | {
      op: "edit_fields";
      node_id: string;
      fields?: Record<string, string>;
      items?: string[];
      styles?: Record<string, FieldStyle>;
    }
  | { op: "edit_runs"; node_id: string; runs: Run[] }
  | {
      op: "insert";
      parent_id: string;
      after_id: string | null;
      node: NewNode;
    }
  | { op: "delete"; node_id: string }
  | { op: "hide" | "unhide"; node_id: string }
  | { op: "set_style"; style: Record<string, unknown> }
  | { op: "set_adapter"; adapter: string }
  | { op: "accept_change" | "reject_change"; op_id: string };

export type { Change, StyleSpec };
export { ApiError };

/** Fetch an authenticated file and save it (a plain link can't carry the bearer token). */
export async function download(path: string, filename: string): Promise<void> {
  const token = getToken();
  const response = await fetch(
    path,
    token === null ? {} : { headers: { Authorization: `Bearer ${token}` } },
  );
  if (!response.ok) throw await errorFromResponse(response);
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}
