#!/usr/bin/env bash
# PostToolUse hook: format the file Claude just edited. Never blocks (always exits 0).
# Reads the hook JSON on stdin and extracts tool_input.file_path without needing jq.
# Portable across Linux/macOS and Windows (Git Bash): picks a Python that actually runs
# (on Windows `python3` is often the Microsoft Store stub) and matches on a
# forward-slash path relative to the project root, so `D:\...\backend\x.py` works too.
set -u

py=""
for cand in python3 python py; do
  if command -v "$cand" >/dev/null 2>&1 && "$cand" -c 'import sys' >/dev/null 2>&1; then
    py="$cand"
    break
  fi
done
[ -z "$py" ] && exit 0

root="${CLAUDE_PROJECT_DIR:-$(pwd)}"

# Prints "<absolute path>\t<path relative to root, forward slashes>", or nothing
# if the path is missing, isn't a file, or lies outside the project root.
paths=$("$py" -c '
import json, os, sys
root = sys.argv[1]
try:
    f = json.load(sys.stdin).get("tool_input", {}).get("file_path", "")
except Exception:
    sys.exit(0)
if not f:
    sys.exit(0)
f = os.path.abspath(os.path.join(root, f))
if not os.path.isfile(f):
    sys.exit(0)
try:
    rel = os.path.relpath(f, root).replace(os.sep, "/")
except ValueError:  # different drive on Windows
    sys.exit(0)
if rel.startswith("../"):
    sys.exit(0)
print(f + "\t" + rel)
' "$root" 2>/dev/null)
[ -z "${paths:-}" ] && exit 0
file="${paths%%$'\t'*}"
rel="${paths#*$'\t'}"

case "$rel" in
  backend/*.py)
    (cd "$root/backend" && uv run ruff format "$file" >/dev/null 2>&1 && uv run ruff check --fix "$file" >/dev/null 2>&1) || true
    ;;
  web/*.ts|web/*.tsx|web/*.css)
    (cd "$root/web" && npx --no-install prettier --write "$file" >/dev/null 2>&1) || true
    ;;
esac
exit 0
