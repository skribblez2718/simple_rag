#!/usr/bin/env bash
# scripts/test.sh — Run all test suites in one command.
#
# Usage:
#   ./scripts/test.sh              # run everything: unit + integration + frontend
#   ./scripts/test.sh backend      # pytest only
#   ./scripts/test.sh frontend     # vitest only
#   ./scripts/test.sh typecheck    # tsc --noEmit
#   ./scripts/test.sh --quick      # skip integration tests (faster)
#
# Exit code is non-zero if any suite fails. Each suite runs even if the
# previous one failed, so the user sees all problems in one run.

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

TARGET="${1:-all}"
QUICK=false
[[ ${2:-} == "--quick" || ${1:-} == "--quick" ]] && QUICK=true

C_OK=$'\033[1;32m'; C_ERR=$'\033[1;31m'; C_DIM=$'\033[2m'; C_RESET=$'\033[0m'
[[ -t 1 ]] || { C_OK=""; C_ERR=""; C_DIM=""; C_RESET=""; }

declare -a RESULTS=()
FAILED=0

run_suite() {
  local name="$1"; shift
  printf '%s[test]%s %s …\n' "$C_DIM" "$C_RESET" "$name"
  if "$@"; then
    printf '%s[test]%s %s %spassed%s\n' "$C_DIM" "$C_RESET" "$name" "$C_OK" "$C_RESET"
    RESULTS+=("PASS  $name")
  else
    printf '%s[test]%s %s %sFAILED%s\n' "$C_DIM" "$C_RESET" "$name" "$C_ERR" "$C_RESET"
    RESULTS+=("FAIL  $name")
    FAILED=1
  fi
}

run_backend_unit() {
  .venv/bin/python -m pytest tests/unit/ -q --no-header
}

run_backend_integration() {
  .venv/bin/python -m pytest tests/integration/ -q --no-header
}

run_frontend_tests() {
  (cd frontend && bun run test:run)
}

run_frontend_typecheck() {
  (cd frontend && bun run typecheck)
}

# Need .venv to run pytest
if [[ "$TARGET" == "all" || "$TARGET" == "backend" ]]; then
  if [[ ! -d .venv ]]; then
    printf '%s[test]%s ERROR: .venv/ not found. Run: python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"\n' \
      "$C_ERR" "$C_RESET"
    exit 1
  fi
fi

if [[ "$TARGET" == "all" || "$TARGET" == "backend" ]]; then
  run_suite "backend unit"        run_backend_unit
  if ! $QUICK; then
    run_suite "backend integration" run_backend_integration
  else
    printf '%s[test]%s skipping backend integration (--quick)\n' "$C_DIM" "$C_RESET"
  fi
fi

if [[ "$TARGET" == "all" || "$TARGET" == "frontend" ]]; then
  if [[ ! -d frontend/node_modules ]]; then
    printf '%s[test]%s ERROR: frontend/node_modules not found. Run: cd frontend && bun install\n' \
      "$C_ERR" "$C_RESET"
    exit 1
  fi
  run_suite "frontend vitest"    run_frontend_tests
  if [[ "$TARGET" == "all" || "$TARGET" == "typecheck" ]]; then
    run_suite "frontend typecheck" run_frontend_typecheck
  fi
fi

if [[ "$TARGET" == "typecheck" ]]; then
  run_suite "frontend typecheck" run_frontend_typecheck
fi

echo
printf '%s[test]%s Summary:\n' "$C_DIM" "$C_RESET"
for r in "${RESULTS[@]}"; do
  echo "  $r"
done

if (( FAILED )); then
  printf '%s[test]%s One or more suites FAILED\n' "$C_ERR" "$C_RESET"
  exit 1
fi
printf '%s[test]%s All suites passed.\n' "$C_OK" "$C_RESET"
