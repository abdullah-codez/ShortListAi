---
paths:
  - "backend/**/*.py"
---

# Python backend rules

- Python 3.12. Fully typed. `mypy --strict` must pass in `docmodel`, `adapters`, `tailor`, `llm` and `rules`. No `Any` in public signatures there.
- Pydantic v2 models for everything that crosses a boundary (API, DB JSON, LLM I/O, graph state). Use `model_config = ConfigDict(extra="forbid", frozen=True)` for docmodel types.
- Respect the dependency direction in `docs/ARCHITECTURE.md`: `docmodel` imports nothing from the project, and the API never imports `llm`. `import-linter` enforces this, so don't silence it.
- Async I/O (`psycopg` async, `httpx`) in the API and workers. CPU-bound work (pdfplumber, rendering, SSIM) runs in `asyncio.to_thread` or a process pool. Never block the event loop.
- Every `asyncio.create_task` is stored and awaited or cancelled (v1 bug S7).
- **Errors:** raise typed exceptions (`ModelUnavailable`, `InvalidOutput`, `BudgetExceeded`, `CompileFailed`, `ReplicaUnsupported`). The API maps them to the error codes in `docs/API.md`. Never `except Exception: pass`. Never return made-up data on failure.
- **No silent fallbacks** that produce resume content (invariant 6 in `CLAUDE.md`).
- **Logging:** use `structlog` with JSON output and include `run_id`, `user_id` and `stage`. **Never log resume text, JD text, prompts or model outputs**, only ids, counts and timings.
- **SQL:** parameterised queries only, in `store/repos/`. Every query that touches user data takes `user_id` and filters by it.
- **Configuration:** read env vars once in `shortlist/config.py` (pydantic-settings), and don't call `os.environ` elsewhere. Tests are the only exception (service switches such as `SHORTLIST_REQUIRE_SERVICES`, see `docs/TESTING.md`). Ruff's `TID251` enforces this.
- **New dependencies:** check the licence first (no AGPL/GPL), add with `uv add`, and mention the dependency in the PR description.
