#!/usr/bin/env bash
# Usage: run-eval.sh <suite> <command...>
# Runs an eval command and classifies the result for .github/workflows/eval.yml:
#   status=not_run  the runner is a stub: it prints the exact sentinel line
#                   "eval-<suite>: NOT IMPLEMENTED (...)" (backend/evals/*.py); no metrics exist
#   status=ran      the runner produced output to compare with the baseline
# A non-zero exit from the command fails the step. Writes `status` to $GITHUB_OUTPUT and a
# line to $GITHUB_STEP_SUMMARY when those are set (they are in GitHub Actions).
set -euo pipefail

suite="$1"
shift

log="$(mktemp)"
trap 'rm -f "$log"' EXIT

"$@" 2>&1 | tee "$log"

# Anchored to the stub's sentinel, so a real runner that merely mentions the phrase still
# counts as "ran" and goes through the gate.
if grep -qE "^eval-${suite}: NOT IMPLEMENTED \(" "$log"; then
  status="not_run"
  echo "::warning title=${suite} eval NOT RUN::The ${suite} eval runner is a stub. No metrics were computed and no gate was checked."
  summary="| ${suite} | **NOT RUN** (stub runner; no metrics, no gate) |"
else
  status="ran"
  summary="| ${suite} | ran; see the gate job for the baseline comparison |"
fi

echo "status=${status}" >> "${GITHUB_OUTPUT:-/dev/null}"
if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
  if ! grep -q "^| Suite |" "$GITHUB_STEP_SUMMARY" 2>/dev/null; then
    printf '| Suite | Result |\n| --- | --- |\n' >> "$GITHUB_STEP_SUMMARY"
  fi
  echo "$summary" >> "$GITHUB_STEP_SUMMARY"
fi
echo "${suite}: ${status}"
