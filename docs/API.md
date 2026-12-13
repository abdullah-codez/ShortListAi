# API contract

Base path `/v1`. JSON bodies use the Pydantic models from `DOCUMENT_MODEL.md` and `TAILORING_PIPELINE.md`. Every route except `/v1/health` requires `Authorization: Bearer <Supabase JWT>` (decision O-01). A user can only see their own resumes, documents, runs and answers. Anyone else's id returns **404**, not 403, so ids can't be probed.

Change this file **before** changing routes (`/contract-change`).

## Errors

```json
{ "error": { "code": "replica_unsupported", "message": "Plain-language message for the user", "detail": {} } }
```

| HTTP | Codes |
| --- | --- |
| 400 | `invalid_input`, `latex_parse_error` (detail: line, col), `invalid_op` (detail: op index, reason) |
| 401 | `unauthenticated` |
| 404 | `not_found` |
| 409 | `version_conflict` (detail: current version) |
| 413 | `file_too_large`, `text_too_long` |
| 415 | `unsupported_file_type` |
| 422 | `replica_unsupported`, `not_ready` |
| 429 | `quota_exceeded` (detail: resets_at), `rate_limited` |
| 5xx | `internal`, `model_unavailable`, `budget_exceeded`, `compile_failed` |

The envelope is `ErrorEnvelope` in `backend/src/shortlist/api/errors.py`, exported to the web client by `make types`. A unit test keeps its codes equal to this table.

## Resumes

| Method + path | Body | Returns |
| --- | --- | --- |
| `POST /resumes` | multipart `file` (PDF) | `201 {resume_id, run_id}`; ingest is queued |
| `GET /resumes` | — | `[{resume_id, filename, status, tier, created_at}]` |
| `GET /resumes/{id}` | — | `{resume_id, status: ingesting\|ready\|needs_review\|unsupported\|failed, tier, score: {original_pages, replica_pages, reasons[], missing_lines[], can_accept} (D-70), fonts_substituted[], base_document_id}` |
| `GET /resumes/{id}/review` | — | `{status, tier, original_pages: [url], replica_pages: [url], replica_ready, reasons[], missing_lines[], fonts_substituted[], can_accept, base_document_id}` (signed URLs, 10 min; D-70) |
| `POST /resumes/{id}/accept` | — | `{status: "ready"}`; `409 not_ready` when there is no replica with every line placed |
| `POST /resumes/{id}/template` | `{adapter: "generic", preset}` | `{status: "ready", base_document_id}`; a new studio version with the preset's style and the same content. The base's arrangement of entry rows per section type (and its header line breaks) stays in `adapter_params`: the template changes the look, not which fields a row shows (D-83) |
| `DELETE /resumes/{id}` | — | `204`; deletes files, documents, facts and runs (`SECURITY.md`) |

## Tailor runs

| Method + path | Body | Returns |
| --- | --- | --- |
| `POST /tailor-runs` | `{resume_id, jd_text, context_text?}` | `201 {run_id}`. Charges quota; refunded if the run fails |
| `GET /tailor-runs/{id}` | — | `{run_id, status: queued\|running\|awaiting_cards\|done\|failed, stage, document_id?, coverage?, ats?, role?, gap_note?, error?, cost_usd}`. `role` (D-87, when done) is `{relation: same|related|different, posting_title, action: rename|keep}`; `different` means the resume is for another field and the studio warns. `ats` is the ATS match (D-85): `{before}` once the job description is read, `{before, after}` when the run is done; each is `{score, keyword_score, parse_score, must_found, must_total, nice_found, nice_total, unscored, keywords: [{requirement_id, requirement, priority, terms, found: exact\|equivalent\|missing, matched}], sections, contact, title?, title_found?}` (`title` is the posting's job title when the role check found it, D-87). A failed run's `error.code` may also be `role_mismatch`: the resume is for another field than the job and meets none of its must-haves (D-87); no quota is used. `coverage` is `{must_met, must_total, nice_met, nice_total}` plus, when the page count was checked, `{pages, target_pages, over_pages, hidden, tightened}`; `over_pages > 0` means the result is still over the original's length |
| `GET /tailor-runs/{id}/cards` | — | `{cards: Card[]}` (only while `awaiting_cards`) |
| `POST /tailor-runs/{id}/cards` | `{answers: [{card_id, value: str \| number \| bool \| str[] \| null}]}` (`null` = skip). `yes_no`: a bool or a note (≤ 300 chars). `number`: a number with `0 < n ≤ 1e9` when the card has a `unit`, or a note (≤ 300 chars, not starting with a negative number). `short_text`: ≤ 300 chars. `keywords` (the picker, D-88): a list of terms from the card's `options` (any case; returned in the card's spelling, deduplicated). Anything else is `400 invalid_input` | `202`; the graph resumes |

## Documents (studio)

| Method + path | Body | Returns |
| --- | --- | --- |
| `GET /documents` | — | `[{id, resume_id, kind, run_id?, current_version, created_at}]`, newest first |
| `GET /documents/{id}` | `?version=` (default latest) | `DocumentVersion` + `{pdf_url, layout_map, tex_line_map}` |
| `PATCH /documents/{id}` | `{base_version, ops: StudioOp[]}` | `200 {version}`; compile queued; `409` if `base_version` isn't the latest |
| `PUT /documents/{id}/latex` | `{base_version, tex}` | `200 {version, raw_nodes: [id]}` or `400 latex_parse_error` |
| `GET /documents/{id}/latex` | `?version=` | `{tex, line_map}` |
| `POST /documents/{id}/revert` | `{to_version}` | `200 {version}` (a new version copying `to_version`) |
| `POST /documents/{id}/promote` | `{version}` | `200`; becomes the resume's base document version |
| `GET /documents/{id}/export` | `?format=pdf\|tex\|overleaf&version=` | `format=pdf` redirects (302) to a signed link, `409 not_ready` before the compile finishes; `format=tex` is a download. `overleaf` is not in v1 |

`StudioOp` is a tagged union, `{op: "move", node_id, parent_id, after_id}` and so on. The list of ops is in `DOCUMENT_MODEL.md` → "Studio operations".

## Profile

| Method + path | Body | Returns |
| --- | --- | --- |
| `GET /profile/answers` | — | `[{id, key, question, value, created_at, run_id}]` |
| `PATCH /profile/answers/{id}` | `{value}` | `200` |
| `DELETE /profile/answers/{id}` | — | `204` |
| `GET /me` | — | `{user_id, email, quota: {used, limit, resets_at}}` |

## WebSocket

`GET /v1/ws?token=<JWT>`. After connecting, the client subscribes:

```json
{"type": "subscribe", "run_id": "…", "after_seq": 0}
{"type": "subscribe", "document_id": "…", "after_seq": 0}
```

Each subscription replays from its own `after_seq` (at most 20 per socket). A malformed message gets `{"type": "error", "error": {"code": "invalid_input", "message": "…"}}` and the socket stays open.

The server sends events in `seq` order, replaying from `after_seq`:

```json
{"seq": 12, "type": "stage", "run_id": "…", "stage": "claim_map", "status": "done", "pct": 45, "message": "Matched 7 of 9 requirements"}
{"seq": 13, "type": "cards", "run_id": "…", "count": 3}
{"seq": 20, "type": "compiled", "document_id": "…", "version": 4, "pdf_url": "…", "layout_map": {…}}  // layout_map as in STUDIO.md; the worker also stores it as layout.json
{"seq": 21, "type": "failed", "run_id": "…", "error": {"code": "model_unavailable", "message": "…"}}
```

The server pings every 20 s. On reconnect, the client resubscribes with its last `seq`. A token that doesn't verify, or one that expires while connected, closes the socket with code 4401 (after the handshake, so browsers see the code). `compiled` events carry a signed `pdf_url` (10 min) made when the event is sent.

## Health

`GET /v1/health` → `{status, db, storage, compiler, llm: {provider, reachable}}`. No auth. No secrets in the output.

## Development only

`GET /v1/dev/files/{bucket}/{path}?expires=&sig=` serves files for the signed links that local storage makes (`STORAGE_BACKEND=local`, D-61). With Supabase Storage it answers 404.
