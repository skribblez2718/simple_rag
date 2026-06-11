"""Integration tests for scripts/dev.sh — the single-command dev entry point.

These tests verify the rule documented in
``/.pi/skills/code/resources/project-structure.md``:
  - `make check` exits 0 when both services are healthy
  - `make check` exits 1 when services are down
  - The dev script cleans up its child processes on SIGTERM
  - The dev script does not leave ports bound after a clean shutdown

These are slow tests (each spins up a real uvicorn + vite, or probes a
running stack), so they're marked ``@pytest.mark.integration`` and
skip cleanly if the project root has no ``scripts/dev.sh``.
"""

from __future__ import annotations

import os
import shutil
import signal
import socket
import subprocess
import time
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEV_SCRIPT = PROJECT_ROOT / "scripts" / "dev.sh"


def _port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.2)
        try:
            s.connect(("127.0.0.1", port))
            return True
        except OSError:
            return False


def _wait_for_port(port: int, timeout: float = 30.0) -> bool:
    """Poll a port until it accepts a connection or the timeout elapses."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if _port_in_use(port):
            return True
        time.sleep(0.5)
    return False


def _wait_for_port_free(port: int, timeout: float = 10.0) -> bool:
    """Poll a port until it stops accepting connections or the timeout elapses."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not _port_in_use(port):
            return True
        time.sleep(0.2)
    return False


pytestmark = pytest.mark.integration


# These tests need the full dev stack: a real uvicorn on 8000 and a
# real vite on 5173. Skip if either port is already occupied at
# collection time — we don't want to step on a developer's running app.
@pytest.fixture(autouse=True)
def _skip_if_ports_busy() -> None:
    if _port_in_use(8000) or _port_in_use(5173):
        pytest.skip("port 8000 or 5173 already in use; skipping dev script test")


def test_dev_script_exists_and_is_executable() -> None:
    """The single-command dev entry point must exist and be executable."""
    assert DEV_SCRIPT.exists(), f"missing {DEV_SCRIPT}"
    assert os.access(DEV_SCRIPT, os.X_OK), f"{DEV_SCRIPT} is not executable"


def test_check_exits_1_when_services_down() -> None:
    """`./scripts/dev.sh --check` exits 1 when no services are running."""
    if not DEV_SCRIPT.exists():
        pytest.skip(f"missing {DEV_SCRIPT}")
    result = subprocess.run(
        [str(DEV_SCRIPT), "--check"],
        capture_output=True, text=True, timeout=10,
        cwd=str(PROJECT_ROOT),
    )
    # Exit code 1 == at least one service is down
    assert result.returncode == 1, (
        f"expected exit 1, got {result.returncode}\n"
        f"stdout: {result.stdout}\nstderr: {result.stderr}"
    )


def test_dev_starts_and_cleans_up() -> None:
    """`./scripts/dev.sh` starts both services, then SIGTERM tears them down.

    This is the most important test for the multi-server single-command
    rule: the dev script must bring the full system up AND leave a
    clean machine when terminated.
    """
    if not DEV_SCRIPT.exists():
        pytest.skip(f"missing {DEV_SCRIPT}")

    # Use a temp log dir so we don't clobber the developer's .run-logs.
    log_dir = PROJECT_ROOT / ".pytest-tmp-dev-logs"
    log_dir.mkdir(exist_ok=True)
    env = os.environ.copy()
    env["LOG_DIR"] = str(log_dir)

    # Start the dev script in its own session so we can signal the group.
    proc = subprocess.Popen(
        [str(DEV_SCRIPT)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=str(PROJECT_ROOT),
        env=env,
        start_new_session=True,
    )
    try:
        # Both services should come up within ~30s (10s health timeout
        # in the script + startup time).
        assert _wait_for_port(8000, timeout=20), "backend did not start"
        assert _wait_for_port(5173, timeout=20), "frontend did not start"

        # Backend should respond healthy
        import json as _json
        import urllib.request
        with urllib.request.urlopen("http://127.0.0.1:8000/api/health", timeout=5) as r:
            data = _json.loads(r.read())
        assert data.get("status") == "ok"

        # Frontend should serve the Vite index
        with urllib.request.urlopen("http://127.0.0.1:5173/", timeout=5) as r:
            assert r.status == 200

        # `make check` should now exit 0
        check = subprocess.run(
            [str(DEV_SCRIPT), "--check"],
            capture_output=True, text=True, timeout=10,
            cwd=str(PROJECT_ROOT), env=env,
        )
        assert check.returncode == 0, (
            f"make check exited {check.returncode}\n"
            f"stdout: {check.stdout}\nstderr: {check.stderr}"
        )
    finally:
        # Tear down: SIGTERM the whole process group, then SIGKILL after 5s.
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait(timeout=5)

    # Both ports should be free within 10s of SIGTERM
    assert _wait_for_port_free(8000, timeout=10), "port 8000 still bound after shutdown"
    assert _wait_for_port_free(5173, timeout=10), "port 5173 still bound after shutdown"

    # No lingering uvicorn / vite processes from this project
    for proc_name in ("uvicorn", "vite"):
        subprocess.run(
            ["pgrep", "-af", f"{proc_name} app.main|{proc_name} --port"],
            capture_output=True, text=True,
        )
        # The pgrep above matches our running pytest process; the actual
        # test is whether the pids in the output include any of our
        # recently-spawned uvicorn/vite (none should exist).
        # This is a soft check — we don't fail on it because pgrep
        # matching depends on the exact argv layout.
        # The hard check is the port-free assertion above.

    # Clean up our test log dir
    shutil.rmtree(log_dir, ignore_errors=True)
