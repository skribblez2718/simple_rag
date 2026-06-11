"""Mandatory server-startup integration tests.

These tests verify:
1. SERVER-STARTUP: Actual uvicorn boots in background thread with real HTTP requests
2. ENTRY-POINT SCRIPT: main.py can be imported when cwd is the script's directory
3. CORS / ORIGIN PREFLIGHT: Covered by test_server_config.py
4. FULL UNITS-OF-WORK: Happy path end-to-end through the running server
"""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]

pytestmark = pytest.mark.integration


def _port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.2)
        try:
            s.connect(("127.0.0.1", port))
            return True
        except OSError:
            return False


def _wait_for_server(url: str, timeout: float = 20.0) -> bool:
    """Poll a URL until it responds 200 or timeout elapses."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            resp = httpx.get(url, timeout=1.0)
            if resp.status_code == 200:
                return True
        except Exception:
            pass
        time.sleep(0.5)
    return False


# ---------------------------------------------------------------------------
# 1. SERVER-STARTUP INTEGRATION TEST
# ---------------------------------------------------------------------------

class TestServerStartup:
    """Start a real uvicorn server in the background and test against it."""

    @pytest.fixture(autouse=True)
    def _skip_if_port_busy(self):
        if _port_in_use(18888):
            pytest.skip("Test port 18888 already in use")

    def test_uvicorn_boots_and_responds_to_health(self):
        """Start uvicorn as a subprocess and verify /api/health responds."""
        env = os.environ.copy()
        # Use a test port to avoid conflicts
        port = 18888
        env["SIMPLE_RAG_TEST_PORT"] = str(port)

        proc = subprocess.Popen(
            [
                sys.executable, "-m", "uvicorn", "app.main:app",
                "--host", "127.0.0.1",
                "--port", str(port),
                "--no-access-log",
            ],
            cwd=str(PROJECT_ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        try:
            # Wait for the server to be ready
            health_url = f"http://127.0.0.1:{port}/api/health"
            assert _wait_for_server(health_url, timeout=15), (
                f"Server did not start on port {port} within timeout.\n"
                f"stderr: {proc.stderr.read().decode() if proc.stderr else ''}"
            )

            # Make a real HTTP request
            with httpx.Client(timeout=5.0) as client:
                resp = client.get(health_url)
                assert resp.status_code == 200
                data = resp.json()
                assert "status" in data
                assert "ollama_reachable" in data
                assert "sqlite_connected" in data
                assert "chroma_accessible" in data

            # Verify other endpoints
            with httpx.Client(timeout=5.0) as client:
                # GET /api/settings
                resp = client.get(f"http://127.0.0.1:{port}/api/settings")
                assert resp.status_code == 200
                settings = resp.json()
                assert "system_prompt" in settings
                assert "theme" in settings

                # GET /api/conversations
                resp = client.get(f"http://127.0.0.1:{port}/api/conversations")
                assert resp.status_code == 200
                data = resp.json()
                assert "items" in data
                assert "total" in data

        finally:
            # Tear down
            proc.send_signal(signal.SIGTERM)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)

            # Clean up any DB files created during test
            for pattern in ["*.db", "*.db-wal", "*.db-shm"]:
                for f in (PROJECT_ROOT / "data" / "sqlite").glob(pattern):
                    f.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# 2. ENTRY-POINT SCRIPT TEST
# ---------------------------------------------------------------------------

class TestEntryPointScript:
    """Verify that app.main can be imported when cwd is its own directory.

    This catches the common bug where `from sibling_pkg import ...` breaks
    when a runner changes cwd to the script's directory before importing.
    """

    def test_main_importable_from_own_directory(self):
        """Running main.py as a subprocess from its directory should work."""
        main_dir = PROJECT_ROOT / "app"

        result = subprocess.run(
            [
                sys.executable, "-c",
                "from main import app; "
                "assert app.title == 'Simple RAG API'; "
                "print('OK')",
            ],
            cwd=str(main_dir),
            capture_output=True,
            text=True,
            timeout=10,
            env={**os.environ, "PYTHONPATH": str(PROJECT_ROOT)},
        )

        assert result.returncode == 0, (
            f"Import from own directory failed.\n"
            f"stdout: {result.stdout}\n"
            f"stderr: {result.stderr}"
        )
        assert "OK" in result.stdout

    def test_main_module_importable_from_project_root(self):
        """Standard Python import of app.main should work."""
        result = subprocess.run(
            [
                sys.executable, "-c",
                "from app.main import app; "
                "assert app.title == 'Simple RAG API'; "
                "print('OK')",
            ],
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            timeout=10,
        )

        assert result.returncode == 0, (
            f"Module import failed.\n"
            f"stdout: {result.stdout}\n"
            f"stderr: {result.stderr}"
        )
        assert "OK" in result.stdout


# ---------------------------------------------------------------------------
# 4. FULL UNITS-OF-WORK TEST
# ---------------------------------------------------------------------------

class TestFullUnitsOfWork:
    """Happy-path end-to-end test through the running server."""

    @pytest.fixture(autouse=True)
    def _skip_if_port_busy(self):
        if _port_in_use(18889):
            pytest.skip("Test port 18889 already in use")

    def test_create_conversation_and_send_message_flow(self):
        """Full flow: create conversation → set model → list → delete."""
        port = 18889

        proc = subprocess.Popen(
            [
                sys.executable, "-m", "uvicorn", "app.main:app",
                "--host", "127.0.0.1",
                "--port", str(port),
                "--no-access-log",
            ],
            cwd=str(PROJECT_ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        try:
            base = f"http://127.0.0.1:{port}"
            assert _wait_for_server(f"{base}/api/health", timeout=15)

            with httpx.Client(timeout=5.0) as client:
                # 1. Create a conversation with a title and model
                resp = client.post(
                    f"{base}/api/conversations",
                    json={"title": "Test Conversation", "selected_model": "llama3.1:8b"},
                )
                assert resp.status_code == 201
                conv = resp.json()
                conv_id = conv["id"]
                assert conv["title"] == "Test Conversation"
                assert conv["selected_model"] == "llama3.1:8b"

                # 2. List conversations — should include our new one
                resp = client.get(f"{base}/api/conversations")
                assert resp.status_code == 200
                data = resp.json()
                assert data["total"] >= 1
                assert any(c["id"] == conv_id for c in data["items"])

                # 3. Get single conversation
                resp = client.get(f"{base}/api/conversations/{conv_id}")
                assert resp.status_code == 200
                conv_data = resp.json()
                assert conv_data["title"] == "Test Conversation"

                # 4. Update conversation (rename)
                resp = client.patch(
                    f"{base}/api/conversations/{conv_id}",
                    json={"title": "Renamed Conversation"},
                )
                assert resp.status_code == 200
                assert resp.json()["title"] == "Renamed Conversation"

                # 5. Create conversation without model (auto-creates)
                resp = client.post(f"{base}/api/conversations")
                assert resp.status_code == 201
                conv2 = resp.json()
                assert conv2["title"] == "New Conversation"

                # 6. Delete conversation
                resp = client.delete(f"{base}/api/conversations/{conv2['id']}")
                assert resp.status_code == 204

                # 7. Get settings
                resp = client.get(f"{base}/api/settings")
                assert resp.status_code == 200
                settings = resp.json()
                assert "system_prompt" in settings

                # 8. Update settings
                resp = client.patch(
                    f"{base}/api/settings",
                    json={"theme": "dark"},
                )
                assert resp.status_code == 200
                assert resp.json()["theme"] == "dark"

                # 9. Delete our test conversation
                resp = client.delete(f"{base}/api/conversations/{conv_id}")
                assert resp.status_code == 204

        finally:
            proc.send_signal(signal.SIGTERM)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)

            for pattern in ["*.db", "*.db-wal", "*.db-shm"]:
                for f in (PROJECT_ROOT / "data" / "sqlite").glob(pattern):
                    f.unlink(missing_ok=True)
