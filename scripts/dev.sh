#!/usr/bin/env bash
# scripts/dev.sh — Start simple_rag backend + frontend in one command.
#
# Usage:
#   ./scripts/dev.sh                # start both, block until Ctrl-C
#   ./scripts/dev.sh backend        # start only the FastAPI backend
#   ./scripts/dev.sh frontend       # start only the Vite frontend
#   ./scripts/dev.sh --check        # exit 0 if both come up healthy, 1 otherwise
#
# Environment overrides:
#   BACKEND_HOST    (default 127.0.0.1)
#   BACKEND_PORT    (default 8000)
#   FRONTEND_PORT   (default 5173)
#   HEALTH_TIMEOUT  (default 30s — how long to wait for /api/health)
#   LOG_DIR         (default ./.run-logs)
#
# The script backgrounds each server, captures its PID, and traps SIGINT/
# SIGTERM so Ctrl-C cleans up both children (not just the foregrounded one).
# Per-server logs go to $LOG_DIR/{backend,frontend}.log so the terminal
# stays readable. Set LOG_DIR=/dev/stderr if you want inline logs.

set -euo pipefail

# ---------- args ----------
TARGET="all"
if [[ ${1:-} == "--check" ]]; then
  TARGET="check"
elif [[ ${1:-} == "backend" || ${1:-} == "frontend" ]]; then
  TARGET="$1"
elif [[ ${1:-} == "all" || -z ${1:-} ]]; then
  TARGET="all"
elif [[ ${1:-} == "-h" || ${1:-} == "--help" ]]; then
  sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'
  exit 0
else
  echo "Unknown argument: $1" >&2
  sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'
  exit 2
fi

# ---------- config ----------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

BACKEND_HOST="${BACKEND_HOST:-127.0.0.1}"
BACKEND_PORT="${BACKEND_PORT:-8000}"
FRONTEND_PORT="${FRONTEND_PORT:-5173}"
HEALTH_TIMEOUT="${HEALTH_TIMEOUT:-30}"
LOG_DIR="${LOG_DIR:-$PROJECT_ROOT/.run-logs}"

# Colors (auto-disable when not a TTY)
if [[ -t 1 ]]; then
  C_RESET=$'\033[0m'
  C_BE=$'\033[1;36m'   # backend
  C_FE=$'\033[1;35m'   # frontend
  C_OK=$'\033[1;32m'
  C_ERR=$'\033[1;31m'
  C_DIM=$'\033[2m'
else
  C_RESET=""; C_BE=""; C_FE=""; C_OK=""; C_ERR=""; C_DIM=""
fi

# ---------- helpers ----------
log()  { printf '%s[dev]%s %s\n' "$C_DIM" "$C_RESET" "$*"; }
ok()   { printf '%s[dev]%s %s\n' "$C_OK"  "$C_RESET" "$*"; }
err()  { printf '%s[dev]%s %s\n' "$C_ERR" "$C_RESET" "$*" >&2; }
be()   { printf '%s[backend]%s %s\n'  "$C_BE"  "$C_RESET" "$*"; }
fe()   { printf '%s[frontend]%s %s\n' "$C_FE"  "$C_RESET" "$*"; }

require() {
  if ! command -v "$1" >/dev/null 2>&1; then
    err "Missing required tool: $1"
    return 1
  fi
}

# ---------- preflight ----------
if [[ "$TARGET" != "check" ]]; then
  mkdir -p "$LOG_DIR"
  log "Logs: $LOG_DIR/{backend,frontend}.log"
  require python3
  if [[ "$TARGET" == "all" || "$TARGET" == "backend" ]]; then
    [[ -d .venv ]] || { err "No .venv/ found. Run: python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'"; exit 1; }
  fi
  if [[ "$TARGET" == "all" || "$TARGET" == "frontend" ]]; then
    require bun
    [[ -d frontend/node_modules ]] || { err "No frontend/node_modules. Run: cd frontend && bun install"; exit 1; }
  fi
fi

# ---------- child PIDs and cleanup ----------
BACKEND_PID=""
FRONTEND_PID=""
TAIL_PID=""

# Track every PID we spawned (including grandchildren) so cleanup can
# signal each one explicitly. We deliberately do NOT signal our own
# process group, because that would re-fire this same trap (the group
# includes dev.sh itself) and cause a cascade.
ALL_CHILD_PIDS=()

cleanup() {
  local sig="${1:-TERM}"
  log "Shutting down (signal=$sig)…"
  # Send the signal to each tracked child in parallel. Negative PID
  # argument intentionally not used — see comment above.
  for pid in "${ALL_CHILD_PIDS[@]}"; do
    [[ -n "$pid" ]] && kill -"$sig" "$pid" 2>/dev/null || true
  done
  # Give children a moment, then force-kill anyone still alive.
  sleep 0.7
  for pid in "${ALL_CHILD_PIDS[@]}"; do
    [[ -n "$pid" ]] && kill -KILL "$pid" 2>/dev/null || true
  done
  log "Done."
}
# Use 'exit 0' on cleanup so a Ctrl-C after teardown doesn't dump a
# non-zero exit code in the user's terminal.
trap 'cleanup INT;  exit 0' INT
trap 'cleanup TERM; exit 0' TERM

# Register a child PID for cleanup tracking.
register_child() {
  local pid="$1"
  ALL_CHILD_PIDS+=("$pid")
}

# ---------- health probe ----------
wait_for_health() {
  local url="http://$BACKEND_HOST:$BACKEND_PORT/api/health"
  local deadline=$(( $(date +%s) + HEALTH_TIMEOUT ))
  while (( $(date +%s) < deadline )); do
    if curl -fsS --max-time 1 "$url" >/dev/null 2>&1; then
      return 0
    fi
    sleep 0.5
  done
  return 1
}

# ---------- start backend ----------
start_backend() {
  be "Starting uvicorn on $BACKEND_HOST:$BACKEND_PORT…"
  # Run in a subshell so I can background + capture PID without races.
  (
    exec .venv/bin/python -m uvicorn app.main:app \
      --host "$BACKEND_HOST" --port "$BACKEND_PORT" \
      --no-access-log \
      >"$LOG_DIR/backend.log" 2>&1
  ) &
  BACKEND_PID=$!
  register_child "$BACKEND_PID"
  be "PID=$BACKEND_PID  log=$LOG_DIR/backend.log"

  if wait_for_health; then
    be "Healthy: http://$BACKEND_HOST:$BACKEND_PORT/api/health"
  else
    err "Backend did not become healthy within ${HEALTH_TIMEOUT}s. Last log lines:"
    tail -n 20 "$LOG_DIR/backend.log" >&2 || true
    cleanup TERM
    exit 1
  fi
}

# ---------- start frontend ----------
start_frontend() {
  fe "Starting vite on port $FRONTEND_PORT (proxied to backend)…"
  local fe_log="$LOG_DIR/frontend.log"
  (
    cd frontend
    exec bun run dev -- --port "$FRONTEND_PORT" --host "$BACKEND_HOST" \
      >"$fe_log" 2>&1
  ) &
  FRONTEND_PID=$!
  register_child "$FRONTEND_PID"
  fe "PID=$FRONTEND_PID  log=$fe_log"
}

# ---------- --check mode ----------
if [[ "$TARGET" == "check" ]]; then
  # Use a short health-timeout for --check so the failure path is
  # snappy. 3s is enough for a healthy service; for an unhealthy one,
  # we want to fail fast rather than wait HEALTH_TIMEOUT (30s) for
  # each port. Override via CHECK_HEALTH_TIMEOUT if needed.
  probe_timeout="${CHECK_HEALTH_TIMEOUT:-3}"
  saved_timeout="$HEALTH_TIMEOUT"
  HEALTH_TIMEOUT="$probe_timeout"
  if wait_for_health; then
    ok "Backend healthy on http://$BACKEND_HOST:$BACKEND_PORT"
    if curl -fsS --max-time 1 "http://$BACKEND_HOST:$FRONTEND_PORT/" >/dev/null 2>&1; then
      ok "Frontend reachable on http://$BACKEND_HOST:$FRONTEND_PORT"
    else
      err "Frontend not reachable on port $FRONTEND_PORT"
      exit 1
    fi
    exit 0
  else
    err "Backend not healthy on http://$BACKEND_HOST:$BACKEND_PORT"
    exit 1
  fi
  # Unreachable in practice — the two branches above both exit.
  HEALTH_TIMEOUT="$saved_timeout"
fi

# ---------- go ----------
log "Starting simple_rag (target=$TARGET) — Ctrl-C to stop"

if [[ "$TARGET" == "all" || "$TARGET" == "backend" ]]; then
  start_backend
fi
if [[ "$TARGET" == "all" || "$TARGET" == "frontend" ]]; then
  start_frontend
fi

if [[ "$TARGET" == "all" ]]; then
  log "Both services up. Tailing logs (Ctrl-C to stop)…"
  log "  Backend : http://$BACKEND_HOST:$BACKEND_PORT  (OpenAPI at /docs)"
  log "  Frontend: http://$BACKEND_HOST:$FRONTEND_PORT"
  log "  Ollama  : http://localhost:11434  (must be running separately)"
  log ""
  # Foreground the log tailer. The cleanup trap fires on SIGINT/SIGTERM
  # and kills the whole process group (dev.sh + tail + uvicorn + vite +
  # bun). If one of the children dies on its own, the loop notices and
  # we exit (the tail process will also exit when its log files are
  # closed/recreated). Otherwise, this blocks until the user hits Ctrl-C.
  tail -n +1 -F "$LOG_DIR/backend.log" "$LOG_DIR/frontend.log" 2>/dev/null &
  TAIL_PID=$!
  register_child "$TAIL_PID"
  # Wait for any of: tail exits, a child exits, or a signal arrives
  # (the trap will run cleanup and exit). Plain `wait $TAIL_PID` blocks
  # but is interruptible by signals in bash.
  wait "$TAIL_PID" 2>/dev/null || true
  log "Tailing process exited; waiting briefly for children to settle."
  # Give children up to 2s to exit on their own (e.g. uvicorn graceful
  # shutdown) before we escalate. Don't re-fire the trap here — that
  # would cause a cleanup loop.
  for _ in 1 2 3 4; do
    if ! kill -0 "$BACKEND_PID"  2>/dev/null && ! kill -0 "$FRONTEND_PID" 2>/dev/null; then
      break
    fi
    sleep 0.5
  done
  # If any child is still alive, kill it directly (skip the trap, skip
  # the group signal — that would re-enter the trap).
  [[ -n "$BACKEND_PID"  ]] && kill -KILL "$BACKEND_PID"  2>/dev/null || true
  [[ -n "$FRONTEND_PID" ]] && kill -KILL "$FRONTEND_PID" 2>/dev/null || true
  exit 0
else
  log "Foregrounding $TARGET. Ctrl-C to stop."
  case "$TARGET" in
    backend)  wait "$BACKEND_PID"  || true ;;
    frontend) wait "$FRONTEND_PID" || true ;;
  esac
  cleanup TERM
fi
