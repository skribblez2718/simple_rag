"""Integration tests for the settings REST API."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient


@pytest.fixture
def app_client():
    """Create an ASGI test client with isolated temp storage."""
    tmpdir = Path(tempfile.mkdtemp())
    sqlite_dir = tmpdir / "sqlite"
    sqlite_dir.mkdir(parents=True)

    db_path = sqlite_dir / "test_settings.db"

    import app.db.schema as schema_mod

    original_path = schema_mod.DB_PATH
    schema_mod.DB_PATH = db_path
    schema_mod.init_schema(db_path)

    from app.main import app

    transport = ASGITransport(app=app)
    client = AsyncClient(transport=transport, base_url="http://test")

    yield client, db_path

    schema_mod.DB_PATH = original_path
    shutil.rmtree(tmpdir, ignore_errors=True)


class TestSettingsAPI:
    """Settings endpoint integration tests."""

    @pytest.mark.asyncio
    async def test_get_settings_returns_all_keys(self, app_client) -> None:
        """GET /api/settings should return all settings."""
        client, db_path = app_client

        resp = await client.get("/api/settings")
        assert resp.status_code == 200
        data = resp.json()
        assert "system_prompt" in data
        assert "theme" in data
        assert "last_used_model" in data
        assert "embedding_model" in data

    @pytest.mark.asyncio
    async def test_patch_theme_setting(self, app_client) -> None:
        """PATCH /api/settings should update theme."""
        client, db_path = app_client

        resp = await client.patch("/api/settings", json={"theme": "dark"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["theme"] == "dark"
